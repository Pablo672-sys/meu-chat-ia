import hashlib
import hmac
import json
import os
import re
import secrets
import time
from pathlib import Path
from urllib.parse import quote_plus

import requests
import streamlit as st
from groq import Groq

# ============================================================
# ROCKET IA — versão atualizada
# Motor: Groq Cloud | Pesquisa: DuckDuckGo | Imagens: Pollinations
# ============================================================

st.set_page_config(
    page_title="ROCKET IA",
    page_icon="🚀",
    layout="wide",
    initial_sidebar_state="expanded",
)

APP_DIR = Path(".")
USERS_FILE = APP_DIR / "usuarios_cadastrados.json"
HISTORY_PREFIX = "historico_"
MODEL_ID = "openai/gpt-oss-120b"
REQUEST_TIMEOUT = 20

SYSTEM_PROMPT = """
Você é a ROCKET IA, uma assistente inteligente, clara, prática e confiável.
Responda em português do Brasil, a menos que o usuário peça outro idioma.

REGRAS DE QUALIDADE:
1. Não invente fatos, fontes, links, resultados de testes ou funcionalidades.
2. Quando não tiver certeza, diga claramente o que precisa ser confirmado.
3. Em perguntas atuais, use os resultados de pesquisa fornecidos quando existirem.
4. Diferencie fatos encontrados na pesquisa de explicações suas.
5. Para programação, entregue soluções completas quando solicitado:
   explique onde salvar cada arquivo, dependências, comandos para Windows/PowerShell
   e como testar. Não diga que algo foi executado se não foi.
6. Ao corrigir código, preserve a estrutura existente sempre que possível.
7. Se houver erro, analise a mensagem concreta; não invente uma causa.
8. Seja didática, organizada e objetiva. Não prometa perfeição nem ausência absoluta de erros.
"""

# ------------------------- Segurança / arquivos -------------------------

def carregar_json(caminho: Path, padrao):
    if not caminho.exists():
        return padrao
    try:
        with caminho.open("r", encoding="utf-8") as arquivo:
            dados = json.load(arquivo)
        return dados
    except (OSError, json.JSONDecodeError):
        return padrao


def salvar_json(caminho: Path, dados):
    temporario = caminho.with_suffix(caminho.suffix + ".tmp")
    with temporario.open("w", encoding="utf-8") as arquivo:
        json.dump(dados, arquivo, ensure_ascii=False, indent=2)
    temporario.replace(caminho)


def hash_senha(senha: str, salt: bytes | None = None) -> str:
    if salt is None:
        salt = secrets.token_bytes(16)
    derivada = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), salt, 310_000)
    return f"pbkdf2_sha256${salt.hex()}${derivada.hex()}"


def verificar_senha(registro, senha: str):
    # Compatibilidade: contas antigas guardavam a senha em texto puro.
    if isinstance(registro, str) and registro.startswith("pbkdf2_sha256$"):
        try:
            _, salt_hex, hash_esperado = registro.split("$", 2)
            calculado = hash_senha(senha, bytes.fromhex(salt_hex)).split("$", 2)[2]
            return hmac.compare_digest(calculado, hash_esperado), False
        except (ValueError, TypeError):
            return False, False

    if isinstance(registro, str):
        return hmac.compare_digest(registro, senha), True
    return False, False


def nome_historico(usuario: str) -> Path:
    seguro = re.sub(r"[^a-zA-Z0-9_-]", "_", usuario)[:40]
    return APP_DIR / f"{HISTORY_PREFIX}{seguro}.json"


def carregar_usuarios():
    dados = carregar_json(USERS_FILE, {})
    return dados if isinstance(dados, dict) else {}


def salvar_historico(usuario, mensagens):
    salvar_json(nome_historico(usuario), mensagens)


def carregar_historico(usuario):
    dados = carregar_json(nome_historico(usuario), [])
    if not isinstance(dados, list):
        return []
    return [
        item for item in dados
        if isinstance(item, dict)
        and item.get("role") in ("user", "assistant")
        and isinstance(item.get("content"), str)
    ]


# ------------------------- Serviços externos -------------------------

def obter_chave_groq():
    chave = os.getenv("GROQ_API_KEY", "").strip()
    if chave:
        return chave
    try:
        return str(st.secrets.get("GROQ_API_KEY", "")).strip()
    except Exception:
        return ""


def pesquisar_na_internet(termo: str, quantidade: int = 5) -> str:
    """Pesquisa simples via DuckDuckGo HTML; pode falhar se o site bloquear scraping."""
    url = "https://html.duckduckgo.com/html/"
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 Chrome/120 Safari/537.36"
        )
    }
    try:
        resposta = requests.post(
            url,
            data={"q": termo},
            headers=headers,
            timeout=REQUEST_TIMEOUT,
        )
        resposta.raise_for_status()

        from bs4 import BeautifulSoup

        soup = BeautifulSoup(resposta.text, "html.parser")
        resultados = []
        for item in soup.select(".result")[:quantidade]:
            titulo = item.select_one(".result__title")
            trecho = item.select_one(".result__snippet")
            link = item.select_one(".result__url")
            if titulo or trecho:
                resultados.append(
                    "Título: " + (titulo.get_text(" ", strip=True) if titulo else "Não informado")
                    + "\nTrecho: " + (trecho.get_text(" ", strip=True) if trecho else "Não informado")
                    + "\nEndereço: " + (link.get_text(" ", strip=True) if link else "Não informado")
                )
        if resultados:
            return "\n\n".join(resultados)
        return "A pesquisa não retornou trechos legíveis."
    except Exception as erro:
        return f"Pesquisa indisponível nesta tentativa ({type(erro).__name__})."


def gerar_url_imagem(descricao: str) -> str:
    prompt = quote_plus(descricao)
    seed = int(time.time())
    return (
        f"https://image.pollinations.ai/prompt/{prompt}"
        f"?seed={seed}&width=1024&height=1024&nologo=true"
    )


def baixar_imagem(url: str):
    resposta = requests.get(url, timeout=60)
    resposta.raise_for_status()
    tipo = resposta.headers.get("content-type", "image/jpeg")
    extensao = "png" if "png" in tipo else "jpg"
    return resposta.content, extensao


def criar_cliente_groq():
    chave = obter_chave_groq()
    if not chave:
        return None
    return Groq(api_key=chave, timeout=90, max_retries=2)


def responder_com_groq(prompt: str, historico: list, pesquisar: bool):
    cliente = criar_cliente_groq()
    if cliente is None:
        raise RuntimeError(
            "A chave GROQ_API_KEY não foi encontrada. Configure-a em "
            "Streamlit → App settings → Secrets."
        )

    contexto_web = (
        pesquisar_na_internet(prompt)
        if pesquisar
        else "Pesquisa na web não solicitada para esta mensagem."
    )

    sistema = (
        SYSTEM_PROMPT
        + "\n\nRESULTADOS DA PESQUISA (podem estar incompletos; confira antes de afirmar):\n"
        + contexto_web
    )

    mensagens = [{"role": "system", "content": sistema}]
    for item in historico[-12:]:
        if item.get("role") in ("user", "assistant"):
            mensagens.append({"role": item["role"], "content": item["content"]})
    mensagens.append({"role": "user", "content": prompt})

    resultado = cliente.chat.completions.create(
        model=MODEL_ID,
        messages=mensagens,
        temperature=0.2,
        max_completion_tokens=8192,
    )
    texto = resultado.choices[0].message.content
    if not texto:
        raise RuntimeError("A Groq retornou uma resposta vazia.")
    return texto, contexto_web


# ------------------------- Estado da aplicação -------------------------

for chave, valor in {
    "logado": False,
    "usuario_atual": None,
    "messages": [],
}.items():
    if chave not in st.session_state:
        st.session_state[chave] = valor


# ------------------------- Interface -------------------------

st.title("🚀 ROCKET IA")
st.caption("Super pesquisa • Programação • Conversas • Geração de imagens")
st.divider()

if not st.session_state.logado:
    aba_login, aba_cadastro = st.tabs(["🔑 Entrar", "📝 Criar conta"])

    with aba_login:
        st.subheader("Acessar sua conta")
        usuario = st.text_input("Usuário", key="login_usuario").strip().lower()
        senha = st.text_input("Senha", type="password", key="login_senha")

        if st.button("Entrar na ROCKET IA", type="primary", use_container_width=True):
            usuarios = carregar_usuarios()
            registro = usuarios.get(usuario)
            valido, era_antiga = verificar_senha(registro, senha) if registro is not None else (False, False)

            if valido:
                if era_antiga:
                    usuarios[usuario] = hash_senha(senha)
                    salvar_json(USERS_FILE, usuarios)
                st.session_state.logado = True
                st.session_state.usuario_atual = usuario
                st.session_state.messages = carregar_historico(usuario)
                st.rerun()
            else:
                st.error("Usuário ou senha incorretos.")

    with aba_cadastro:
        st.subheader("Criar novo operador")
        novo_usuario = st.text_input("Novo usuário", key="cadastro_usuario").strip().lower()
        nova_senha = st.text_input("Nova senha", type="password", key="cadastro_senha")
        confirmar = st.text_input("Confirmar senha", type="password", key="cadastro_confirmar")

        if st.button("Criar conta", use_container_width=True):
            usuarios = carregar_usuarios()
            if not re.fullmatch(r"[a-z0-9_-]{3,24}", novo_usuario):
                st.warning("Use de 3 a 24 caracteres: letras sem acento, números, _ ou -.")
            elif len(nova_senha) < 8:
                st.warning("A senha precisa ter pelo menos 8 caracteres.")
            elif nova_senha != confirmar:
                st.error("As senhas não coincidem.")
            elif novo_usuario in usuarios:
                st.error("Esse usuário já existe.")
            else:
                usuarios[novo_usuario] = hash_senha(nova_senha)
                salvar_json(USERS_FILE, usuarios)
                st.success("Conta criada! Agora entre pela aba Entrar.")

else:
    usuario = st.session_state.usuario_atual

    with st.sidebar:
        st.title("🛸 SYSTEM CONTROL")
        st.write(f"Operador: **{usuario.upper()}**")
        st.metric("Mensagens enviadas", sum(1 for m in st.session_state.messages if m["role"] == "user"))
        st.markdown("### ⚙️ Motor ativo")
        st.code(f"Modelo: {MODEL_ID}\nEngine: Groq Cloud\nPesquisa: DuckDuckGo\nImagens: Pollinations")
        st.caption("A Groq aplica limites de uso conforme o plano da conta.")
        st.divider()

        pesquisar_padrao = st.toggle("Pesquisar na web por padrão", value=True)
        if st.button("🗑️ Limpar conversa", use_container_width=True):
            st.session_state.messages = []
            salvar_historico(usuario, [])
            st.rerun()

        if st.button("🚪 Encerrar sessão", use_container_width=True):
            st.session_state.logado = False
            st.session_state.usuario_atual = None
            st.session_state.messages = []
            st.rerun()

    # Histórico
    for indice, mensagem in enumerate(st.session_state.messages):
        with st.chat_message(mensagem["role"]):
            if mensagem.get("type") == "image":
                st.image(mensagem["content"], caption=mensagem.get("prompt_user", "Imagem gerada"))
                try:
                    dados, ext = baixar_imagem(mensagem["content"])
                    st.download_button(
                        "📥 Baixar imagem",
                        data=dados,
                        file_name=f"rocket_ia_{indice}.{ext}",
                        mime=f"image/{'png' if ext == 'png' else 'jpeg'}",
                        key=f"download_hist_{indice}",
                    )
                except Exception:
                    st.caption("Não foi possível baixar esta imagem novamente pelo link salvo.")
            else:
                st.markdown(mensagem["content"])

    if not st.session_state.messages:
        st.info("Olá! Sou a ROCKET IA. Pode pedir explicações, pesquisas, códigos ou imagens.")
        col1, col2 = st.columns(2)
        with col1:
            if st.button("💡 Fato científico", use_container_width=True):
                st.session_state.prompt_rapido = "Conte um fato científico surpreendente e explique como sabemos que é verdadeiro."
                st.rerun()
        with col2:
            if st.button("🎨 Criar imagem futurista", use_container_width=True):
                st.session_state.prompt_rapido = "Crie uma imagem de um carro esportivo futurista cyberpunk."
                st.rerun()

    prompt = st.chat_input("Pergunte algo, peça um código ou solicite uma imagem...")
    if "prompt_rapido" in st.session_state:
        prompt = st.session_state.pop("prompt_rapido")

    if prompt:
        st.session_state.messages.append({"role": "user", "content": prompt})
        salvar_historico(usuario, st.session_state.messages)

        texto_lower = prompt.lower()
        gatilhos_imagem = (
            "crie uma imagem", "gere uma imagem", "gerar uma imagem",
            "faça uma imagem", "desenhe", "crie uma foto", "gere uma foto",
        )
        gatilho = next((g for g in gatilhos_imagem if g in texto_lower), None)

        if gatilho:
            descricao = prompt[texto_lower.find(gatilho) + len(gatilho):].strip(" :,-")
            if not descricao:
                descricao = prompt
            with st.chat_message("assistant"):
                with st.spinner("🎨 Preparando a imagem..."):
                    url = gerar_url_imagem(descricao)
                    try:
                        dados, ext = baixar_imagem(url)
                        st.image(dados, caption=f"Imagem: {descricao}")
                        st.download_button(
                            "📥 Baixar imagem",
                            data=dados,
                            file_name=f"rocket_ia_{int(time.time())}.{ext}",
                            mime=f"image/{'png' if ext == 'png' else 'jpeg'}",
                        )
                        st.session_state.messages.append({
                            "role": "assistant",
                            "type": "image",
                            "content": url,
                            "prompt_user": descricao,
                        })
                        salvar_historico(usuario, st.session_state.messages)
                    except Exception as erro:
                        st.error(f"Não consegui gerar/baixar a imagem agora: {erro}")
            st.rerun()

        else:
            with st.chat_message("assistant"):
                try:
                    with st.spinner("🧠 A ROCKET IA está pensando..."):
                        resposta, contexto = responder_com_groq(
                            prompt,
                            st.session_state.messages[:-1],
                            pesquisar=pesquisar_padrao,
                        )
                    st.markdown(resposta)
                    st.session_state.messages.append({"role": "assistant", "content": resposta})
                    salvar_historico(usuario, st.session_state.messages)
                except Exception as erro:
                    st.error(f"Não consegui concluir esta resposta: {erro}")
                    st.caption("Confira a chave, o acesso ao modelo e os limites da sua conta Groq.")

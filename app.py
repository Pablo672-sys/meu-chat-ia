
import ast
import datetime
import json
import operator
import os
import re
import time
import urllib.parse

import requests
import streamlit as st

try:
    from bs4 import BeautifulSoup
except ImportError:
    BeautifulSoup = None


# =========================================================
# CONFIGURAÇÃO
# =========================================================

st.set_page_config(
    page_title="AI DO PABLO",
    page_icon="🤖",
    layout="wide"
)

BANCO_USUARIOS = "usuarios_cadastrados.json"

POLLINATIONS_TEXT = "https://text.pollinations.ai/"
POLLINATIONS_IMAGE = "https://image.pollinations.ai/prompt/"

SESSION_DEFAULTS = {
    "logado": False,
    "usuario_atual": "",
    "chat_selecionado": "Chat Principal",
    "mensagens": []
}

for chave, valor in SESSION_DEFAULTS.items():
    if chave not in st.session_state:
        st.session_state[chave] = valor


# =========================================================
# VISUAL
# =========================================================

st.markdown("""
<style>
.stApp {
    background: #090d18;
    color: #ffffff;
}

section[data-testid="stSidebar"] {
    background: #10182a;
}

h1, h2, h3 {
    color: #ffffff;
}

p, label {
    color: #dce5ff;
}

.stButton > button {
    background: linear-gradient(90deg, #635bff, #00b8ff);
    color: white;
    border: none;
    border-radius: 12px;
    font-weight: bold;
    min-height: 42px;
}

.stButton > button:hover {
    border: 1px solid #ffffff;
    color: white;
}

div[data-testid="stChatMessage"] {
    border-radius: 15px;
    padding: 10px;
    background: #111a2e;
}

div[data-testid="stChatInput"] {
    border-radius: 15px;
}

.pablo-title {
    text-align: center;
    font-size: 44px;
    font-weight: 900;
    background: linear-gradient(90deg, #756bff, #00d4ff);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
}

.pablo-subtitle {
    text-align: center;
    color: #9baed3;
    margin-bottom: 25px;
}
</style>
""", unsafe_allow_html=True)


# =========================================================
# BANCO DE USUÁRIOS
# =========================================================

def carregar_usuarios():
    if os.path.exists(BANCO_USUARIOS):
        try:
            with open(BANCO_USUARIOS, "r", encoding="utf-8") as arquivo:
                dados = json.load(arquivo)
                if isinstance(dados, dict):
                    return dados
        except (json.JSONDecodeError, OSError):
            pass

    return {}


def salvar_usuarios(usuarios):
    with open(BANCO_USUARIOS, "w", encoding="utf-8") as arquivo:
        json.dump(usuarios, arquivo, ensure_ascii=False, indent=4)


# =========================================================
# HISTÓRICO DE CONVERSAS
# =========================================================

def arquivo_chats(usuario):
    nome_seguro = re.sub(r"[^a-zA-Z0-9_-]", "_", usuario)
    return f"chats_salvos_{nome_seguro}.json"


def carregar_todos_chats(usuario):
    caminho = arquivo_chats(usuario)

    if os.path.exists(caminho):
        try:
            with open(caminho, "r", encoding="utf-8") as arquivo:
                dados = json.load(arquivo)
                if isinstance(dados, dict):
                    return dados
        except (json.JSONDecodeError, OSError):
            pass

    return {"Chat Principal": []}


def salvar_todos_chats(usuario, chats):
    with open(arquivo_chats(usuario), "w", encoding="utf-8") as arquivo:
        json.dump(chats, arquivo, ensure_ascii=False, indent=4)


# =========================================================
# PESQUISA NA INTERNET
# =========================================================

@st.cache_data(show_spinner=False, ttl=1800)
def pesquisar_na_web(termo):
    url = "https://html.duckduckgo.com/html/"

    try:
        resposta = requests.get(
            url,
            params={"q": termo},
            headers={
                "User-Agent": "Mozilla/5.0"
            },
            timeout=12
        )

        resposta.raise_for_status()

        if BeautifulSoup is None:
            return "A pesquisa foi acessada, mas a biblioteca beautifulsoup4 não está instalada."

        soup = BeautifulSoup(resposta.text, "html.parser")

        resultados = []

        for item in soup.select(".result")[:5]:
            titulo = item.select_one(".result__title")
            trecho = item.select_one(".result__snippet")

            if titulo and trecho:
                resultados.append(
                    f"TÍTULO: {titulo.get_text(' ', strip=True)}\n"
                    f"RESUMO: {trecho.get_text(' ', strip=True)}"
                )

        if not resultados:
            return "Não encontrei resultados úteis para essa pesquisa."

        return "\n\n".join(resultados)

    except requests.RequestException as erro:
        return f"Não consegui pesquisar na internet: {erro}"


def precisa_pesquisar_na_web(texto):
    texto = texto.lower().strip()

    palavras = [
        "pesquise", "pesquisar", "procure", "procura",
        "na internet", "notícias", "noticia",
        "atualmente", "hoje", "preço", "quanto custa",
        "quem criou", "quem inventou", "quando lançou",
        "quando lancou", "últimas novidades", "últimas notícias",
        "site oficial", "fonte", "pesquisa sobre"
    ]

    return any(palavra in texto for palavra in palavras)


# =========================================================
# CÁLCULOS SEGUROS
# =========================================================

OPERADORES = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos
}


def avaliar_conta(no):
    if isinstance(no, ast.Constant):
        if isinstance(no.value, (int, float)) and not isinstance(no.value, bool):
            return no.value

    if isinstance(no, ast.BinOp):
        tipo = type(no.op)

        if tipo not in OPERADORES:
            raise ValueError("Operação não permitida.")

        esquerda = avaliar_conta(no.left)
        direita = avaliar_conta(no.right)

        if isinstance(no.op, ast.Pow) and abs(direita) > 10:
            raise ValueError("Expoente muito grande.")

        resultado = OPERADORES[tipo](esquerda, direita)

        if abs(resultado) > 10**100:
            raise ValueError("Resultado muito grande.")

        return resultado

    if isinstance(no, ast.UnaryOp):
        tipo = type(no.op)

        if tipo not in OPERADORES:
            raise ValueError("Operação não permitida.")

        return OPERADORES[tipo](avaliar_conta(no.operand))

    raise ValueError("Expressão não permitida.")


def resolver_calculo(texto):
    texto_limpo = texto.lower().strip()

    texto_limpo = re.sub(
        r"^(quanto é|quanto e|calcule|calcula|resolva|resolva a conta)\s*",
        "",
        texto_limpo
    )

    texto_limpo = texto_limpo.replace(",", ".")
    texto_limpo = texto_limpo.replace("×", "*")
    texto_limpo = texto_limpo.replace("÷", "/")
    texto_limpo = texto_limpo.replace("^", "**")

    if not re.fullmatch(r"[0-9+\-*/().%\s*]+", texto_limpo):
        return None

    if not re.search(r"[+\-*/%]", texto_limpo):
        return None

    try:
        arvore = ast.parse(texto_limpo, mode="eval")
        resultado = avaliar_conta(arvore.body)

        return f"O resultado é **{resultado:,}**.".replace(",", ".")

    except Exception:
        return None


# =========================================================
# GERAÇÃO DE IMAGENS
# =========================================================

def gerar_url_imagem(prompt):
    texto = urllib.parse.quote(prompt)

    seed = int(time.time())

    return (
        f"{POLLINATIONS_IMAGE}{texto}"
        f"?width=1024&height=1024"
        f"&seed={seed}&nologo=true"
    )


# =========================================================
# CONEXÃO COM A INTELIGÊNCIA ARTIFICIAL
# =========================================================

def chamar_ia_suprema(historico_mensagens, prompt_usuario):

    prompt_usuario = prompt_usuario.strip()

    if not prompt_usuario:
        return "Pode mandar sua pergunta! 😄"

    agora = datetime.datetime.now().strftime("%d/%m/%Y %H:%M")

    # Resposta rápida de horário
    if any(x in prompt_usuario.lower() for x in [
        "que horas são", "que horas sao", "horário atual",
        "horario atual"
    ]):
        return f"Agora são {datetime.datetime.now().strftime('%H:%M')}! ⏰"

    # Cálculos
    calculo = resolver_calculo(prompt_usuario)

    if calculo:
        return calculo

    contexto_web = ""

    if precisa_pesquisar_na_web(prompt_usuario):
        with st.spinner("🔎 Pesquisando na internet..."):
            resultado_web = pesquisar_na_web(prompt_usuario)

        contexto_web = (
            "\n\nINFORMAÇÕES ENCONTRADAS NA INTERNET:\n"
            + resultado_web
            + "\nUse essas informações com cuidado. "
              "Não invente fontes nem fatos que não aparecem nos resultados."
        )

    sistema = f"""
Você é o AI DO PABLO, um assistente de inteligência artificial.

PERSONALIDADE:
- Divertido, inteligente e comunicativo.
- Fale português brasileiro.
- Seja natural, espontâneo e amigável.
- Pode usar emojis sem exagerar.
- Não seja repetitivo.

REGRAS:
- Responda diretamente ao que o usuário perguntou.
- Quando pedirem código, entregue código completo e funcional.
- Não diga que executou ou testou algo se não executou.
- Se não souber, seja honesto.
- Explique erros de maneira simples.
- Não invente informações.

DATA E HORÁRIO:
{agora}

{contexto_web}
"""

    mensagens = [{"role": "system", "content": sistema}]

    # Não repetir a mensagem atual se ela já estiver no histórico.
    historico = historico_mensagens[-12:]

    if historico and historico[-1].get("role") == "user":
        if historico[-1].get("content") == prompt_usuario:
            historico = historico[:-1]

    for mensagem in historico:
        papel = mensagem.get("role")
        conteudo = mensagem.get("content")

        if papel in ("user", "assistant") and isinstance(conteudo, str):
            mensagens.append({
                "role": papel,
                "content": conteudo[:6000]
            })

    mensagens.append({
        "role": "user",
        "content": prompt_usuario
    })

    erros = []

    # Tentativa 1: POST
    try:
        resposta = requests.post(
            POLLINATIONS_TEXT,
            json={
                "messages": mensagens,
                "model": "openai"
            },
            headers={
                "Content-Type": "application/json",
                "User-Agent": "AI-DO-PABLO/1.0"
            },
            timeout=45
        )

        if resposta.status_code == 200:
            texto = resposta.text.strip()

            try:
                dados = resposta.json()

                if isinstance(dados, dict):
                    texto = (
                        dados.get("choices", [{}])[0]
                        .get("message", {})
                        .get("content", texto)
                    )
                    if not texto:
                        texto = dados.get("content", resposta.text)
            except (ValueError, KeyError, IndexError, TypeError):
                pass

            if isinstance(texto, str) and texto.strip():
                return texto.strip()

        erros.append(
            f"POST: HTTP {resposta.status_code} - "
            f"{resposta.text[:300]}"
        )

    except requests.RequestException as erro:
        erros.append(f"POST: {erro}")

    # Tentativa 2: GET
    try:
        prompt_completo = sistema + "\n\n"

        for mensagem in mensagens[-8:]:
            prompt_completo += (
                f"{mensagem['role'].upper()}: "
                f"{mensagem['content']}\n"
            )

        url = (
            POLLINATIONS_TEXT
            + urllib.parse.quote(prompt_completo[:7000])
        )

        resposta = requests.get(
            url,
            params={"model": "openai"},
            headers={
                "User-Agent": "AI-DO-PABLO/1.0"
            },
            timeout=45
        )

        if resposta.status_code == 200:
            texto = resposta.text.strip()

            if texto and not texto.lower().startswith(
                ("error", "payment required", "deprecated")
            ):
                return texto

        erros.append(
            f"GET: HTTP {resposta.status_code} - "
            f"{resposta.text[:300]}"
        )

    except requests.RequestException as erro:
        erros.append(f"GET: {erro}")

    detalhe = "\n".join(erros)

    return (
        "⚠️ **Não consegui conectar à inteligência artificial.**\n\n"
        "O serviço público de IA pode estar indisponível, "
        "com limite de uso ou exigindo autenticação.\n\n"
        f"**Detalhes técnicos:**\n```text\n{detalhe[:1500]}\n```\n\n"
        "Tente novamente mais tarde."
    )


# =========================================================
# LOGIN E CADASTRO
# =========================================================

def tela_login():
    st.markdown(
        '<div class="pablo-title">🤖 AI DO PABLO</div>',
        unsafe_allow_html=True
    )

    st.markdown(
        '<div class="pablo-subtitle">'
        'Sua inteligência artificial pessoal'
        '</div>',
        unsafe_allow_html=True
    )

    coluna1, coluna2, coluna3 = st.columns([1, 1.2, 1])

    with coluna2:
        modo = st.radio(
            "Acesso",
            ["Entrar", "Criar conta"],
            horizontal=True
        )

        if modo == "Entrar":
            usuario = st.text_input("Usuário")
            senha = st.text_input("Senha", type="password")

            if st.button("ENTRAR", use_container_width=True):
                usuarios = carregar_usuarios()

                if usuario in usuarios and usuarios[usuario] == senha:
                    st.session_state.logado = True
                    st.session_state.usuario_atual = usuario
                    st.session_state.chat_selecionado = "Chat Principal"
                    st.rerun()
                else:
                    st.error("Usuário ou senha incorretos.")

        else:
            usuario = st.text_input("Escolha um usuário")
            senha = st.text_input("Escolha uma senha", type="password")
            confirmar = st.text_input("Confirme a senha", type="password")

            if st.button("CRIAR CONTA", use_container_width=True):
                usuarios = carregar_usuarios()

                if len(usuario.strip()) < 3:
                    st.error("O usuário precisa ter pelo menos 3 caracteres.")

                elif len(senha) < 6:
                    st.error("A senha precisa ter pelo menos 6 caracteres.")

                elif senha != confirmar:
                    st.error("As senhas não são iguais.")

                elif usuario in usuarios:
                    st.error("Esse usuário já existe.")

                else:
                    usuarios[usuario] = senha
                    salvar_usuarios(usuarios)

                    st.success("Conta criada! Agora entre.")
                    st.rerun()


# =========================================================
# APLICATIVO PRINCIPAL
# =========================================================

def executar_aplicativo():

    usuario = st.session_state.usuario_atual

    chats = carregar_todos_chats(usuario)

    if not chats:
        chats = {"Chat Principal": []}

    if st.session_state.chat_selecionado not in chats:
        st.session_state.chat_selecionado = list(chats.keys())[0]

    st.markdown(
        '<div class="pablo-title">🤖 AI DO PABLO</div>',
        unsafe_allow_html=True
    )

    st.markdown(
        '<div class="pablo-subtitle">'
        'Converse, pesquise, crie e descubra.'
        '</div>',
        unsafe_allow_html=True
    )

    with st.sidebar:
        st.markdown("## 🤖 AI DO PABLO")
        st.caption(f"Conectado como: {usuario}")

        st.divider()

        st.markdown("### 💬 Conversas")

        nomes_chats = list(chats.keys())

        selecionado = st.selectbox(
            "Escolha uma conversa",
            nomes_chats,
            index=nomes_chats.index(
                st.session_state.chat_selecionado
            )
        )

        if selecionado != st.session_state.chat_selecionado:
            st.session_state.chat_selecionado = selecionado
            st.rerun()

        if st.button("➕ Nova conversa", use_container_width=True):
            novo_nome = f"Conversa {len(chats) + 1}"

            contador = 1
            while novo_nome in chats:
                contador += 1
                novo_nome = f"Conversa {len(chats) + contador}"

            chats[novo_nome] = []
            salvar_todos_chats(usuario, chats)

            st.session_state.chat_selecionado = novo_nome
            st.rerun()

        if st.button("🗑️ Limpar conversa", use_container_width=True):
            chats[st.session_state.chat_selecionado] = []
            salvar_todos_chats(usuario, chats)
            st.rerun()

        if st.button("🚪 Sair da conta", use_container_width=True):
            st.session_state.logado = False
            st.session_state.usuario_atual = ""
            st.rerun()

        st.divider()
        st.caption("AI DO PABLO • Assistente inteligente")

    nome_chat = st.session_state.chat_selecionado
    conversas = chats[nome_chat]

    # Mostrar mensagens anteriores
    for mensagem in conversas:
        with st.chat_message(mensagem["role"]):
            if mensagem.get("type") == "image":
                st.image(mensagem["content"])
            else:
                st.markdown(mensagem["content"])

    texto_input = st.chat_input("Converse com o AI DO PABLO...")

    if texto_input:
        # Salvar pergunta
        conversas.append({
            "role": "user",
            "content": texto_input
        })

        chats[nome_chat] = conversas
        salvar_todos_chats(usuario, chats)

        with st.chat_message("user"):
            st.markdown(texto_input)

        # Detectar solicitação de imagem
        texto_lower = texto_input.lower()

        palavras_imagem = [
            "crie uma imagem",
            "gere uma imagem",
            "gerar imagem",
            "desenhe",
            "criar imagem",
            "faça uma imagem",
            "faca uma imagem"
        ]

        if any(palavra in texto_lower for palavra in palavras_imagem):
            descricao = texto_input

            for palavra in palavras_imagem:
                descricao = re.sub(
                    re.escape(palavra),
                    "",
                    descricao,
                    flags=re.IGNORECASE
                )

            descricao = descricao.strip(" :,-")

            if not descricao:
                descricao = "Uma imagem criativa e bonita"

            url_imagem = gerar_url_imagem(descricao)

            with st.chat_message("assistant"):
                st.markdown("🎨 Preparando sua imagem...")

                try:
                    teste = requests.get(
                        url_imagem,
                        timeout=60,
                        stream=True
                    )

                    if teste.status_code == 200:
                        st.image(url_imagem, caption=descricao)

                        conversas.append({
                            "role": "assistant",
                            "type": "image",
                            "content": url_imagem
                        })
                    else:
                        st.error(
                            f"Não consegui gerar a imagem. "
                            f"HTTP {teste.status_code}"
                        )

                except requests.RequestException as erro:
                    st.error(f"Erro ao gerar imagem: {erro}")

        else:
            with st.chat_message("assistant"):
                with st.spinner("🧠 AI DO PABLO está pensando..."):
                    resposta = chamar_ia_suprema(
                        conversas[:-1],
                        texto_input
                    )

                st.markdown(resposta)

            conversas.append({
                "role": "assistant",
                "content": resposta
            })

        chats[nome_chat] = conversas
        salvar_todos_chats(usuario, chats)


# =========================================================
# INICIALIZAÇÃO
# =========================================================

if not st.session_state.logado:
    tela_login()
else:
    executar_aplicativo()

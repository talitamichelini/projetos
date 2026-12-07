
import os
import sqlite3
import smtplib
import secrets
import uuid
from email.message import EmailMessage
from dotenv import load_dotenv
from flask import (
    Flask, render_template, request, send_file,
    redirect, session
)
from datetime import datetime, timedelta
from apscheduler.schedulers.background import BackgroundScheduler
from io import BytesIO
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.platypus import (
    SimpleDocTemplate,
    Table,
    TableStyle,
    Paragraph,
    Spacer
)
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm

from xml.sax.saxutils import escape

def gerar_pdf_relatorio(nome_mes, tarefas):
    arquivo = BytesIO()

    documento = SimpleDocTemplate(
        arquivo,
        pagesize=landscape(A4),
        rightMargin=1 * cm,
        leftMargin=1 * cm,
        topMargin=1 * cm,
        bottomMargin=1 * cm
    )

    estilos = getSampleStyleSheet()
    elementos = []

    elementos.append(
        Paragraph(f"Relatório mensal — {escape(nome_mes)}", estilos["Title"])
    )
    elementos.append(Spacer(1, 16))

    cabecalho = [
        "Conta", "Entrega", "Serviço", "Profissional",
        "Prazo", "Status final", "Observações"
    ]

    linhas = [cabecalho]

    for tarefa in tarefas:
        prazo = datetime.fromisoformat(
            str(tarefa["prazo"]).replace("Z", "+00:00")
        )

        if prazo.tzinfo:
            prazo = prazo.replace(tzinfo=None)

        if tarefa["status"] == "concluido":
            status = "Concluído"
        elif prazo < datetime.now():
            status = "Atrasado"
        else:
            status = "Em andamento"

        linhas.append([
            Paragraph(escape(str(tarefa["conta_nome"] or "")), estilos["BodyText"]),
            Paragraph(escape(str(tarefa["titulo"] or "")), estilos["BodyText"]),
            Paragraph(escape(str(tarefa["servico_nome"] or "—")), estilos["BodyText"]),
            Paragraph(escape(str(tarefa["profissional_nome"] or "")), estilos["BodyText"]),
            prazo.strftime("%d/%m/%Y %H:%M"),
            status,
            Paragraph(escape(str(tarefa["observacao"] or "—")), estilos["BodyText"])
        ])

    tabela = Table(
        linhas,
        repeatRows=1,
        colWidths=[2.5*cm, # Conta
                    3.5*cm, # Entrega
                    2.8*cm, # Serviço
                    2.7*cm, # Profissional
                    3.4*cm, # Prazo
                    2.7*cm, # Status final
                    4.4*cm  # Observações
                    ]
     )

    tabela.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F5132")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.lightgrey),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("PADDING", (0, 0), (-1, -1), 6),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F2F5F3")])
    ]))

    elementos.append(tabela)
    documento.build(elementos)

    arquivo.seek(0)
    return arquivo

load_dotenv()

app = Flask(__name__)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE", "false").lower() == "true",
    PERMANENT_SESSION_LIFETIME=timedelta(days=30)
)
app.secret_key = os.getenv("SECRET_KEY")

# ===== Anexos (arquivos enviados nas tarefas) =====
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Pasta fora de /static: os arquivos só saem pelas rotas protegidas.
PASTA_ANEXOS = os.getenv("PASTA_ANEXOS") or os.path.join(BASE_DIR, "anexos")
LIMITE_UPLOAD_MB = int(os.getenv("LIMITE_UPLOAD_MB", "15"))
app.config["MAX_CONTENT_LENGTH"] = LIMITE_UPLOAD_MB * 1024 * 1024

TIPOS_PERMITIDOS = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "gif": "image/gif",
    "webp": "image/webp",
    "pdf": "application/pdf",
    "doc": "application/msword",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xls": "application/vnd.ms-excel",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "ppt": "application/vnd.ms-powerpoint",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "txt": "text/plain",
    "csv": "text/csv",
    "zip": "application/zip",
    "mp4": "video/mp4",
    "mov": "video/quicktime",
}

# Tipos que abrem direto no navegador; o resto é baixado.
TIPOS_INLINE = {"png", "jpg", "jpeg", "gif", "webp", "pdf", "mp4", "mov"}
TIPOS_IMAGEM = {"png", "jpg", "jpeg", "gif", "webp"}

# Nome exibido para quem entra pelo ADMIN_TOKEN do .env
NOME_ADMIN_PRINCIPAL = os.getenv("ADMIN_NOME", "Gabrielle")

@app.errorhandler(413)
def arquivo_grande_demais(_erro):
    return {
        "erro": f"Envio maior que o limite de {LIMITE_UPLOAD_MB} MB."
    }, 413

@app.route("/admin/<token>")
def acesso_admin(token):
    token_principal = os.getenv("ADMIN_TOKEN", "")

    # Administradora principal (token do .env)
    if token_principal and secrets.compare_digest(token, token_principal):
        session.clear()
        session["admin_autorizado"] = True
        session["admin_id"] = None
        session["admin_nome"] = NOME_ADMIN_PRINCIPAL
        session.permanent = True
        return redirect("/")

    # Demais administradores (link individual)
    conexao = conectar_banco()
    try:
        admin = conexao.execute("""
            SELECT id, nome
            FROM administradores
            WHERE access_token = ? AND ativo = 1
        """, (token,)).fetchone()
    finally:
        conexao.close()

    if not admin:
        return "Acesso não autorizado.", 403

    session.clear()
    session["admin_autorizado"] = True
    session["admin_id"] = admin["id"]
    session["admin_nome"] = admin["nome"]
    session.permanent = True

    return redirect("/")

@app.before_request
def proteger_painel():
    endpoints_publicos = {
        "acesso_admin",
        "acesso_profissional",
        "listar_tarefas_profissional",
        "atualizar_tarefa_profissional",
        "enviar_anexos_profissional",
        "baixar_anexo_profissional",
        "excluir_anexo_profissional",
        "nova_versao_profissional",
        "comentar_anexo_profissional",
    }

    if request.endpoint in endpoints_publicos:
        return None

    if request.path.startswith("/static/"):
        return None

    if not session.get("admin_autorizado"):
        return "Acesso não autorizado.", 403

    # Administrador desativado perde o acesso na hora.
    admin_id = session.get("admin_id")
    if admin_id is not None:
        conexao = conectar_banco()
        try:
            ativo = conexao.execute(
                "SELECT 1 FROM administradores WHERE id = ? AND ativo = 1",
                (admin_id,)
            ).fetchone()
        finally:
            conexao.close()

        if not ativo:
            session.clear()
            return "Acesso não autorizado.", 403

def enviar_email(destinatario, assunto, mensagem):
    email_remetente = os.getenv("EMAIL_REMETENTE")
    senha_app = os.getenv("EMAIL_SENHA_APP")

    if not email_remetente or not senha_app:
        raise ValueError("Credenciais de e-mail não configuradas.")

    email = EmailMessage()
    email["From"] = email_remetente
    email["To"] = destinatario
    email["Subject"] = assunto
    email.set_content(mensagem)

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as servidor:
        servidor.login(email_remetente, senha_app)
        servidor.send_message(email)

def verificar_tarefas_vencidas():
    preparar_tabela_alertas()

    conexao = conectar_banco()
    try:
        tarefas = conexao.execute("""
            SELECT
                t.id,
                t.titulo,
                t.prazo,
                t.status,
                c.nome AS cliente
            FROM tarefas t
            JOIN contas c ON c.id = t.conta_id
            WHERE LOWER(t.status) != 'concluido'
              AND NOT EXISTS (
                  SELECT 1
                  FROM alertas_enviados a
                  WHERE a.tarefa_id = t.id
              )
        """).fetchall()

        agora = datetime.now()

        for tarefa in tarefas:
            try:
                prazo = datetime.fromisoformat(
                    tarefa["prazo"].replace("Z", "+00:00")
                )

                # Os prazos cadastrados pelo formulário são locais.
                if prazo.tzinfo is not None:
                    prazo = prazo.replace(tzinfo=None)

            except (ValueError, AttributeError):
                continue

            if agora < prazo:
                continue

            destinatario = os.getenv("EMAIL_DESTINATARIO")
            if not destinatario:
                print("Destinatário do e-mail não configurado.")
                return

            assunto = f"Prazo vencido: {tarefa['titulo']}"
            mensagem = (
                "Uma tarefa do Organizador está com o prazo vencido.\n\n"
                f"Cliente: {tarefa['cliente']}\n"
                f"Tarefa: {tarefa['titulo']}\n"
                f"Prazo: {tarefa['prazo']}\n\n"
                "Acesse o Organizador para consultar a tarefa."
            )

            try:
                enviar_email(destinatario, assunto, mensagem)

                conexao.execute("""
                    INSERT INTO alertas_enviados (tarefa_id, enviado_em)
                    VALUES (?, ?)
                """, (tarefa["id"], agora.isoformat()))

                conexao.commit()
                print(f"Alerta enviado para a tarefa {tarefa['id']}.")

            except Exception as erro:
                print(
                    f"Erro ao enviar alerta da tarefa "
                    f"{tarefa['id']}: {erro}"
                )

    finally:
        conexao.close()

def conectar_banco():
    conexao = sqlite3.connect("organizador.db")
    conexao.row_factory = sqlite3.Row
    conexao.execute("PRAGMA foreign_keys = ON")
    return conexao

def preparar_tabela_alertas():
    conexao = conectar_banco()
    try:
        conexao.execute("""
            CREATE TABLE IF NOT EXISTS alertas_enviados (
                tarefa_id INTEGER PRIMARY KEY,
                enviado_em TEXT NOT NULL
            )
        """)
        conexao.commit()
    finally:
        conexao.close()

def preparar_tabela_meses():
    conexao = conectar_banco()
    try:
        conexao.execute("""
            CREATE TABLE IF NOT EXISTS meses_arquivados (
                mes_referencia TEXT PRIMARY KEY,
                nome_mes TEXT NOT NULL,
                total_tarefas INTEGER NOT NULL,
                concluidas INTEGER NOT NULL,
                andamento INTEGER NOT NULL,
                atrasadas INTEGER NOT NULL,
                fechado_em TEXT NOT NULL
            )
        """)
        conexao.commit()
    finally:
        conexao.close()

def preparar_cadastros_ativos():
    conexao = conectar_banco()
    try:
        tabelas = {
            "contas": "ativo",
            "profissionais": "ativo",
             "servicos": "ativo",
        }

        for tabela, coluna in tabelas.items():
            colunas_existentes = conexao.execute(
                f"PRAGMA table_info({tabela})"
            ).fetchall()

            nomes_colunas = [coluna_db["name"] for coluna_db in colunas_existentes]

            if coluna not in nomes_colunas:
                conexao.execute(
                    f"""
                    ALTER TABLE {tabela}
                    ADD COLUMN {coluna} INTEGER NOT NULL DEFAULT 1
                    """
                )

        conexao.commit()
    finally:
        conexao.close()

def preparar_tokens_profissionais():
    conexao = conectar_banco()

    try:
        colunas = conexao.execute(
            "PRAGMA table_info(profissionais)"
        ).fetchall()

        nomes = [coluna["name"] for coluna in colunas]

        if "access_token" not in nomes:
            conexao.execute("""
                ALTER TABLE profissionais
                ADD COLUMN access_token TEXT
            """)

        profissionais = conexao.execute("""
            SELECT id FROM profissionais
            WHERE access_token IS NULL OR access_token = ''
        """).fetchall()

        for profissional in profissionais:
            token = secrets.token_urlsafe(32)

            conexao.execute("""
                UPDATE profissionais
                SET access_token = ?
                WHERE id = ?
            """, (token, profissional["id"]))

        conexao.commit()

    finally:
        conexao.close()

def preparar_tabela_administradores():
    conexao = conectar_banco()
    try:
        conexao.execute("""
            CREATE TABLE IF NOT EXISTS administradores (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nome TEXT NOT NULL,
                access_token TEXT NOT NULL UNIQUE,
                ativo INTEGER NOT NULL DEFAULT 1,
                criado_em TEXT NOT NULL
            )
        """)
        conexao.commit()
    finally:
        conexao.close()

def preparar_tabela_anexos():
    conexao = conectar_banco()
    try:
        conexao.execute("""
            CREATE TABLE IF NOT EXISTS anexos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tarefa_id INTEGER NOT NULL,
                nome_original TEXT NOT NULL,
                arquivo TEXT NOT NULL UNIQUE,
                extensao TEXT NOT NULL,
                tamanho INTEGER NOT NULL,
                enviado_por_tipo TEXT NOT NULL,
                enviado_por_id INTEGER,
                enviado_por_nome TEXT NOT NULL,
                enviado_em TEXT NOT NULL
            )
        """)

        # Colunas do fluxo de aprovação (adicionadas sem perder dados).
        colunas = {
            c["name"] for c in
            conexao.execute("PRAGMA table_info(anexos)").fetchall()
        }
        novas_colunas = {
            "legenda": "TEXT NOT NULL DEFAULT ''",
            "status_aprovacao": "TEXT NOT NULL DEFAULT 'pendente'",
            "grupo_id": "INTEGER",
            "versao": "INTEGER NOT NULL DEFAULT 1",
            "atual": "INTEGER NOT NULL DEFAULT 1",
        }
        for nome, tipo in novas_colunas.items():
            if nome not in colunas:
                conexao.execute(f"ALTER TABLE anexos ADD COLUMN {nome} {tipo}")

        # Cada arquivo é o próprio grupo até ganhar uma nova versão.
        conexao.execute(
            "UPDATE anexos SET grupo_id = id WHERE grupo_id IS NULL"
        )
        # Arquivos enviados pela gestão são referência (sem aprovação).
        conexao.execute("""
            UPDATE anexos SET status_aprovacao = 'referencia'
            WHERE enviado_por_tipo = 'admin'
              AND status_aprovacao = 'pendente'
        """)

        conexao.execute("""
            CREATE INDEX IF NOT EXISTS idx_anexos_tarefa
            ON anexos (tarefa_id)
        """)
        conexao.execute("""
            CREATE INDEX IF NOT EXISTS idx_anexos_grupo
            ON anexos (grupo_id)
        """)

        conexao.execute("""
            CREATE TABLE IF NOT EXISTS comentarios_anexo (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                grupo_id INTEGER NOT NULL,
                anexo_id INTEGER NOT NULL,
                tarefa_id INTEGER NOT NULL,
                autor_tipo TEXT NOT NULL,
                autor_id INTEGER,
                autor_nome TEXT NOT NULL,
                texto TEXT NOT NULL DEFAULT '',
                acao TEXT NOT NULL DEFAULT 'comentario',
                criado_em TEXT NOT NULL
            )
        """)
        conexao.execute("""
            CREATE INDEX IF NOT EXISTS idx_comentarios_grupo
            ON comentarios_anexo (grupo_id)
        """)

        conexao.commit()
    finally:
        conexao.close()

    os.makedirs(PASTA_ANEXOS, exist_ok=True)

def preparar_banco():
    """Roda ao carregar o app (inclusive no PythonAnywhere, via WSGI).
    Todas as etapas são idempotentes: não apagam nem duplicam nada."""
    etapas = [
        preparar_tabela_alertas,
        preparar_tabela_meses,
        preparar_cadastros_ativos,
        preparar_tokens_profissionais,
        preparar_tabela_administradores,
        preparar_tabela_anexos,
    ]

    for etapa in etapas:
        try:
            etapa()
        except Exception as erro:
            print(f"Aviso: falha em {etapa.__name__}: {erro}")

# ===== Funções de anexos =====
LIMITE_LEGENDA = 5000
LIMITE_COMENTARIO = 3000

def nome_seguro_para_exibir(nome):
    """Mantém acentos e espaços, remove caminho e caracteres de controle."""
    nome = os.path.basename(str(nome or "").replace("\\", "/")).strip()
    nome = "".join(c for c in nome if c.isprintable())
    return nome[:150] or "arquivo"

def extensao_de(nome):
    return nome.rsplit(".", 1)[-1].lower() if "." in nome else ""

def agora_iso():
    return datetime.now().isoformat(timespec="seconds")

def comentario_para_dict(c):
    return {
        "id": c["id"],
        "anexo_id": c["anexo_id"],
        "autor_tipo": c["autor_tipo"],
        "autor_nome": c["autor_nome"],
        "texto": c["texto"],
        "acao": c["acao"],
        "criado_em": c["criado_em"],
    }

def anexo_para_dict(anexo, profissional_id=None):
    dados = {
        "id": anexo["id"],
        "tarefa_id": anexo["tarefa_id"],
        "grupo_id": anexo["grupo_id"] or anexo["id"],
        "nome": anexo["nome_original"],
        "extensao": anexo["extensao"],
        "tamanho": anexo["tamanho"],
        "imagem": anexo["extensao"] in TIPOS_IMAGEM,
        "legenda": anexo["legenda"] or "",
        "status": anexo["status_aprovacao"],
        "versao": anexo["versao"],
        "enviado_por_tipo": anexo["enviado_por_tipo"],
        "enviado_por_nome": anexo["enviado_por_nome"],
        "enviado_em": anexo["enviado_em"],
    }

    # Na página do profissional: ele só mexe no que ele mesmo enviou
    # e enquanto o arquivo não estiver aprovado.
    if profissional_id is not None:
        e_dele = (
            anexo["enviado_por_tipo"] == "profissional"
            and anexo["enviado_por_id"] == profissional_id
        )
        dados["pode_excluir"] = e_dele and anexo["status_aprovacao"] != "aprovado"
        dados["pode_nova_versao"] = dados["pode_excluir"]

    return dados

def anexos_das_tarefas(conexao, tarefa_ids, profissional_id=None):
    """Versão atual de cada arquivo, com versões anteriores e comentários."""
    resultado = {tarefa_id: [] for tarefa_id in tarefa_ids}

    if not tarefa_ids:
        return resultado

    marcadores = ",".join("?" for _ in tarefa_ids)
    todos = conexao.execute(f"""
        SELECT *
        FROM anexos
        WHERE tarefa_id IN ({marcadores})
        ORDER BY grupo_id, versao
    """, list(tarefa_ids)).fetchall()

    comentarios = conexao.execute(f"""
        SELECT *
        FROM comentarios_anexo
        WHERE tarefa_id IN ({marcadores})
        ORDER BY criado_em, id
    """, list(tarefa_ids)).fetchall()

    anteriores = {}
    for anexo in todos:
        if not anexo["atual"]:
            anteriores.setdefault(anexo["grupo_id"], []).append({
                "id": anexo["id"],
                "versao": anexo["versao"],
                "nome": anexo["nome_original"],
                "imagem": anexo["extensao"] in TIPOS_IMAGEM,
                "status": anexo["status_aprovacao"],
                "enviado_em": anexo["enviado_em"],
            })

    conversa = {}
    for c in comentarios:
        conversa.setdefault(c["grupo_id"], []).append(comentario_para_dict(c))

    atuais = sorted(
        (a for a in todos if a["atual"]),
        key=lambda a: (a["enviado_em"], a["id"])
    )
    for anexo in atuais:
        dados = anexo_para_dict(anexo, profissional_id)
        dados["versoes_anteriores"] = anteriores.get(dados["grupo_id"], [])
        dados["comentarios"] = conversa.get(dados["grupo_id"], [])
        resultado[anexo["tarefa_id"]].append(dados)

    return resultado

def configuracao_upload():
    return {
        "limite_mb": LIMITE_UPLOAD_MB,
        "extensoes": sorted(TIPOS_PERMITIDOS),
    }

def remover_arquivos(nomes_arquivos):
    for nome in nomes_arquivos:
        caminho = os.path.join(PASTA_ANEXOS, os.path.basename(nome))
        try:
            os.remove(caminho)
        except FileNotFoundError:
            pass
        except OSError as erro:
            print(f"Não foi possível remover o anexo {nome}: {erro}")

def registrar_comentario(conexao, anexo, autor_tipo, autor_id, autor_nome,
                         texto, acao="comentario"):
    conexao.execute("""
        INSERT INTO comentarios_anexo (
            grupo_id, anexo_id, tarefa_id, autor_tipo, autor_id,
            autor_nome, texto, acao, criado_em
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        anexo["grupo_id"] or anexo["id"], anexo["id"], anexo["tarefa_id"],
        autor_tipo, autor_id, autor_nome, texto, acao, agora_iso()
    ))

def salvar_anexos(conexao, tarefa_id, tipo_autor, autor_id, autor_nome,
                  substitui=None):
    """Valida e grava os arquivos de request.files['arquivos'].
    Se `substitui` (um anexo atual) vier preenchido, grava uma nova versão.
    Retorna (lista_de_ids, erro)."""
    arquivos = [
        a for a in request.files.getlist("arquivos")
        if a and a.filename
    ]
    legenda = (request.form.get("legenda") or "").strip()[:LIMITE_LEGENDA]

    if not arquivos:
        return None, "Selecione pelo menos um arquivo."

    if substitui is not None and len(arquivos) != 1:
        return None, "Envie um único arquivo como nova versão."

    # Valida tudo antes de gravar qualquer coisa.
    for arquivo in arquivos:
        extensao = extensao_de(nome_seguro_para_exibir(arquivo.filename))
        if extensao not in TIPOS_PERMITIDOS:
            return None, (
                f"Tipo de arquivo não permitido: {arquivo.filename}. "
                f"Aceitos: {', '.join(sorted(TIPOS_PERMITIDOS))}."
            )

    os.makedirs(PASTA_ANEXOS, exist_ok=True)

    status = "referencia" if tipo_autor == "admin" else "pendente"
    gravados = []
    novos_ids = []
    agora = agora_iso()

    try:
        grupo_id = None
        versao = 1

        if substitui is not None:
            grupo_id = substitui["grupo_id"] or substitui["id"]
            versao = conexao.execute(
                "SELECT MAX(versao) FROM anexos WHERE grupo_id = ?",
                (grupo_id,)
            ).fetchone()[0] + 1
            conexao.execute(
                "UPDATE anexos SET atual = 0 WHERE grupo_id = ?", (grupo_id,)
            )

        for arquivo in arquivos:
            nome_original = nome_seguro_para_exibir(arquivo.filename)
            extensao = extensao_de(nome_original)
            nome_disco = f"{uuid.uuid4().hex}.{extensao}"
            caminho = os.path.join(PASTA_ANEXOS, nome_disco)

            arquivo.save(caminho)
            gravados.append(nome_disco)

            tamanho = os.path.getsize(caminho)
            if tamanho == 0:
                raise ValueError(f"O arquivo {nome_original} está vazio.")

            cursor = conexao.execute("""
                INSERT INTO anexos (
                    tarefa_id, nome_original, arquivo, extensao, tamanho,
                    enviado_por_tipo, enviado_por_id, enviado_por_nome,
                    enviado_em, legenda, status_aprovacao, grupo_id,
                    versao, atual
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
            """, (
                tarefa_id, nome_original, nome_disco, extensao, tamanho,
                tipo_autor, autor_id, autor_nome, agora, legenda, status,
                grupo_id, versao
            ))
            novo_id = cursor.lastrowid
            novos_ids.append(novo_id)

            if grupo_id is None:
                conexao.execute(
                    "UPDATE anexos SET grupo_id = ? WHERE id = ?",
                    (novo_id, novo_id)
                )
            else:
                novo = conexao.execute(
                    "SELECT * FROM anexos WHERE id = ?", (novo_id,)
                ).fetchone()
                registrar_comentario(
                    conexao, novo, tipo_autor, autor_id, autor_nome,
                    f"Enviou a versão {versao}.", "nova_versao"
                )

        conexao.commit()

    except ValueError as erro:
        conexao.rollback()
        remover_arquivos(gravados)
        return None, str(erro)

    except Exception:
        conexao.rollback()
        remover_arquivos(gravados)
        raise

    return novos_ids, None

def excluir_grupo_anexo(conexao, grupo_id):
    """Apaga todas as versões e comentários de um arquivo.
    Retorna os nomes no disco para remover depois do commit."""
    arquivos = [
        a["arquivo"] for a in conexao.execute(
            "SELECT arquivo FROM anexos WHERE grupo_id = ?", (grupo_id,)
        ).fetchall()
    ]
    conexao.execute(
        "DELETE FROM comentarios_anexo WHERE grupo_id = ?", (grupo_id,)
    )
    conexao.execute("DELETE FROM anexos WHERE grupo_id = ?", (grupo_id,))
    return arquivos

def resposta_download(anexo):
    caminho = os.path.join(PASTA_ANEXOS, os.path.basename(anexo["arquivo"]))

    if not os.path.isfile(caminho):
        return {"erro": "Arquivo não encontrado no servidor."}, 404

    extensao = anexo["extensao"]
    resposta = send_file(
        caminho,
        mimetype=TIPOS_PERMITIDOS.get(extensao, "application/octet-stream"),
        as_attachment=extensao not in TIPOS_INLINE,
        download_name=anexo["nome_original"],
    )
    resposta.headers["X-Content-Type-Options"] = "nosniff"
    return resposta

def profissional_por_token(conexao, token):
    return conexao.execute("""
        SELECT id, nome
        FROM profissionais
        WHERE access_token = ? AND ativo = 1
    """, (token,)).fetchone()

def anexo_do_profissional(conexao, anexo_id, profissional_id):
    return conexao.execute("""
        SELECT a.*
        FROM anexos a
        JOIN tarefas t ON t.id = a.tarefa_id
        WHERE a.id = ? AND t.profissional_id = ?
    """, (anexo_id, profissional_id)).fetchone()

def texto_do_corpo(campo, limite):
    dados = request.get_json(silent=True)
    if not isinstance(dados, dict):
        return ""
    valor = dados.get(campo, "")
    return valor.strip()[:limite] if isinstance(valor, str) else ""

def texto(dados, campo):
    valor = dados.get(campo, "")
    return valor.strip() if isinstance(valor, str) else ""

@app.route("/")
def inicio():
    return render_template("index.html")

@app.route("/profissional/<token>")
def acesso_profissional(token):
    conexao = conectar_banco()
    try:
        profissional = conexao.execute("""
            SELECT id, nome
            FROM profissionais
            WHERE access_token = ?
              AND ativo = 1
        """, (token,)).fetchone()

        if not profissional:
            return "Link inválido ou acesso desativado.", 404

        return render_template(
    "profissional.html",
    token=token,
    nome=profissional["nome"]
)
    finally:
        conexao.close()

@app.route("/api/profissional/<token>/tarefas", methods=["GET"])
def listar_tarefas_profissional(token):
    conexao = conectar_banco()

    try:
        profissional = conexao.execute("""
            SELECT id
            FROM profissionais
            WHERE access_token = ? AND ativo = 1
        """, (token,)).fetchone()

        if not profissional:
            return {"erro": "Acesso inválido ou desativado."}, 404

        tarefas = conexao.execute("""
            SELECT
                t.id,
                t.titulo,
                t.prazo,
                t.status,
                t.observacao,
                c.nome AS conta_nome,
                s.nome AS servico_nome
            FROM tarefas t
            JOIN contas c ON c.id = t.conta_id
            LEFT JOIN servicos s ON s.id = t.servico_id
            WHERE t.profissional_id = ?
            ORDER BY t.prazo
        """, (profissional["id"],)).fetchall()

        tarefas = [dict(t) for t in tarefas]
        anexos = anexos_das_tarefas(
            conexao, [t["id"] for t in tarefas], profissional["id"]
        )

        for tarefa in tarefas:
            tarefa["anexos"] = anexos[tarefa["id"]]

        return {"tarefas": tarefas, **configuracao_upload()}

    finally:
        conexao.close()

@app.route(
    "/api/profissional/<token>/tarefas/<int:tarefa_id>",
    methods=["PATCH"]
)
def atualizar_tarefa_profissional(token, tarefa_id):
    dados = request.get_json(silent=True)

    if not isinstance(dados, dict):
        return {"erro": "Dados inválidos."}, 400

    status = texto(dados, "status").lower()
    observacao = dados.get("observacao")

    if status not in {"andamento", "concluido"}:
        return {"erro": "Status inválido."}, 400

    if not isinstance(observacao, str):
        return {"erro": "Observação inválida."}, 400

    conexao = conectar_banco()

    try:
        profissional = conexao.execute("""
            SELECT id
            FROM profissionais
            WHERE access_token = ? AND ativo = 1
        """, (token,)).fetchone()

        if not profissional:
            return {"erro": "Acesso inválido ou desativado."}, 404

        tarefa = conexao.execute("""
            SELECT id
            FROM tarefas
            WHERE id = ? AND profissional_id = ?
        """, (tarefa_id, profissional["id"])).fetchone()

        if not tarefa:
            return {"erro": "Tarefa não encontrada."}, 404

        conexao.execute("""
            UPDATE tarefas
            SET status = ?, observacao = ?
            WHERE id = ? AND profissional_id = ?
        """, (status, observacao, tarefa_id, profissional["id"]))

        conexao.commit()

        return {"mensagem": "Tarefa atualizada com sucesso!"}

    finally:
        conexao.close()

@app.route("/teste-banco")
def teste_banco():
    conexao = conectar_banco()
    try:
        tabelas = conexao.execute("""
            SELECT name FROM sqlite_master
            WHERE type = 'table'
        """).fetchall()
        return {"tabelas": [t["name"] for t in tabelas]}
    finally:
        conexao.close()

# CLIENTES
@app.route("/api/contas", methods=["GET"])
def listar_contas_api():
    conexao = conectar_banco()
    try:
        contas = conexao.execute(
            "SELECT id, nome, ativo FROM contas ORDER BY nome"
        ).fetchall()
        return {"contas": [dict(c) for c in contas]}
    finally:
        conexao.close()

@app.route("/api/contas", methods=["POST"])
def cadastrar_conta_api():
    dados = request.get_json(silent=True)
    nome = texto(dados, "nome") if isinstance(dados, dict) else ""

    if not nome:
        return {"erro": "Informe o nome do cliente."}, 400

    conexao = conectar_banco()
    try:
        cursor = conexao.execute(
            "INSERT INTO contas (nome) VALUES (?)", (nome,)
        )
        conexao.commit()
        return {"id": cursor.lastrowid, "nome": nome}, 201
    finally:
        conexao.close()

# PROFISSIONAIS
@app.route("/api/profissionais", methods=["GET"])
def listar_profissionais_api():
    conexao = conectar_banco()
    try:
        profissionais = conexao.execute("""
            SELECT id, nome, area, ativo FROM profissionais ORDER BY nome
        """).fetchall()
        return {"profissionais": [dict(p) for p in profissionais]}
    finally:
        conexao.close()

@app.route("/api/profissionais/links", methods=["GET"])
def listar_links_profissionais():
    conexao = conectar_banco()

    try:
        profissionais = conexao.execute("""
            SELECT id, nome, access_token
            FROM profissionais
            WHERE ativo = 1 AND access_token IS NOT NULL
            ORDER BY nome
        """).fetchall()

        links = []

        for profissional in profissionais:
            links.append({
                "id": profissional["id"],
                "nome": profissional["nome"],
                "link": request.host_url.rstrip("/")
                        + "/profissional/"
                        + profissional["access_token"]
            })

        return {"profissionais": links}

    finally:
        conexao.close()

@app.route("/api/profissionais", methods=["POST"])
def cadastrar_profissional_api():
    dados = request.get_json(silent=True)

    if not isinstance(dados, dict):
        return {"erro": "Informe os dados do cadastro."}, 400

    nome = texto(dados, "nome")
    servico = texto(dados, "servico") or texto(dados, "area")

    if not nome and not servico:
        return {
            "erro": "Preencha o nome do profissional, o serviço ou ambos."
        }, 400

    conexao = conectar_banco()
    try:
        servico_id = None

        # Cadastra o serviço, se foi informado
        if servico:
            existente = conexao.execute(
                "SELECT id FROM servicos WHERE nome = ? COLLATE NOCASE",
                (servico,)
            ).fetchone()

            if existente:
                servico_id = existente["id"]
            else:
                cursor_servico = conexao.execute(
                    "INSERT INTO servicos (nome) VALUES (?)",
                    (servico,)
                )
                servico_id = cursor_servico.lastrowid

        profissional_id = None

        # Cadastra o profissional, se foi informado
        if nome:
            access_token = secrets.token_urlsafe(32)

            cursor_profissional = conexao.execute("""
                INSERT INTO profissionais (nome, area, servico, access_token)
                VALUES (?, ?, ?, ?)
            """, (nome, servico or "", servico or "", access_token))

            profissional_id = cursor_profissional.lastrowid

            # Vincula o serviço ao profissional
            if servico_id is not None:
                conexao.execute("""
                    INSERT OR IGNORE INTO profissional_servicos
                        (profissional_id, servico_id)
                    VALUES (?, ?)
                """, (profissional_id, servico_id))

        conexao.commit()

        return {
            "mensagem": "Cadastro realizado com sucesso!",
            "profissional_id": profissional_id,
            "servico_id": servico_id
        }, 201

    except sqlite3.IntegrityError:
        conexao.rollback()
        return {
            "erro": "Não foi possível concluir o cadastro. Verifique os dados."
        }, 400

    finally:
        conexao.close()

@app.route("/api/servicos", methods=["GET"])
def listar_servicos_api():
    conexao = conectar_banco()

    try:
        servicos = conexao.execute("""
            SELECT id, nome, ativo
            FROM servicos
            ORDER BY nome
        """).fetchall()

        return {
            "servicos": [
                {
                    "id": servico["id"],
                    "nome": servico["nome"],
                    "ativo": servico["ativo"]
                }
                for servico in servicos
            ]
        }

    finally:
        conexao.close()

@app.route("/api/servicos", methods=["POST"])
def cadastrar_servico_api():
    dados = request.get_json(silent=True)
    nome = texto(dados, "nome") if isinstance(dados, dict) else ""

    if not nome:
        return {"erro": "Informe o nome do serviço."}, 400

    conexao = conectar_banco()
    try:
        existente = conexao.execute(
            "SELECT id, nome FROM servicos WHERE nome = ? COLLATE NOCASE",
            (nome,)
        ).fetchone()

        if existente:
            return {
                "id": existente["id"],
                "nome": existente["nome"],
                "mensagem": "Esse serviço já está cadastrado."
            }, 200

        cursor = conexao.execute(
            "INSERT INTO servicos (nome) VALUES (?)", (nome,)
        )
        conexao.commit()

        return {
            "id": cursor.lastrowid,
            "nome": nome,
            "mensagem": "Serviço cadastrado com sucesso!"
        }, 201
    finally:
        conexao.close()

# DESATIVAR CADASTROS
@app.route("/api/contas/<int:conta_id>/desativar", methods=["PATCH"])
def desativar_conta_api(conta_id):
    return alterar_ativo("contas", conta_id, 0)

@app.route("/api/profissionais/<int:profissional_id>/desativar", methods=["PATCH"])
def desativar_profissional_api(profissional_id):
    return alterar_ativo("profissionais", profissional_id, 0)

@app.route("/api/servicos/<int:servico_id>/desativar", methods=["PATCH"])
def desativar_servico_api(servico_id):
    return alterar_ativo("servicos", servico_id, 0)

def alterar_ativo(tabela, registro_id, ativo):
    conexao = conectar_banco()
    try:
        cursor = conexao.execute(
            f"UPDATE {tabela} SET ativo = ? WHERE id = ?",
            (ativo, registro_id)
        )

        if cursor.rowcount == 0:
            return {"erro": "Cadastro não encontrado."}, 404

        conexao.commit()
        return {"mensagem": "Cadastro desativado com sucesso!"}, 200
    finally:
        conexao.close()

# TAREFAS
@app.route("/api/tarefas", methods=["GET"])
def listar_tarefas_api():
    conexao = conectar_banco()
    try:
        tarefas = conexao.execute("""
            SELECT
                t.id,
                t.conta_id,
                c.nome AS conta_nome,
                t.profissional_id,
                p.nome AS profissional_nome,
                t.titulo,
                t.prazo,
                t.status,
                t.observacao,
                t.servico_id,
                s.nome AS servico_nome,
                (SELECT COUNT(*) FROM anexos a
                 WHERE a.tarefa_id = t.id AND a.atual = 1) AS total_anexos,
                (SELECT COUNT(*) FROM anexos a
                 WHERE a.tarefa_id = t.id AND a.atual = 1
                   AND a.status_aprovacao = 'pendente') AS anexos_pendentes
            FROM tarefas t
            JOIN contas c ON c.id = t.conta_id
            JOIN profissionais p ON p.id = t.profissional_id
            LEFT JOIN servicos s ON s.id = t.servico_id
            ORDER BY t.prazo
        """).fetchall()

        return {"tarefas": [dict(t) for t in tarefas]}
    finally:
        conexao.close()

@app.route("/api/meses", methods=["GET"])
def listar_meses_api():
    conexao = conectar_banco()
    try:
        meses = conexao.execute("""
            SELECT
                mes_referencia,
                nome_mes,
                total_tarefas,
                concluidas,
                andamento,
                atrasadas,
                fechado_em
            FROM meses_arquivados
            ORDER BY mes_referencia DESC
        """).fetchall()

        return {
            "meses": [dict(m) for m in meses]
        }

    finally:
        conexao.close()

@app.route("/api/relatorio-mensal", methods=["GET"])
def baixar_relatorio_mensal():
    conexao = conectar_banco()

    try:
        tarefas = conexao.execute("""
            SELECT
                t.id,
                c.nome AS conta_nome,
                t.titulo,
                s.nome AS servico_nome,
                p.nome AS profissional_nome,
                t.prazo,
                t.status,
                t.observacao
            FROM tarefas t
            LEFT JOIN contas c ON c.id = t.conta_id
            LEFT JOIN servicos s ON s.id = t.servico_id
            LEFT JOIN profissionais p ON p.id = t.profissional_id
            ORDER BY t.prazo ASC
        """).fetchall()

        tarefas = [dict(t) for t in tarefas]

    finally:
        conexao.close()

    agora = datetime.now()

    nomes_meses = [
        "Janeiro", "Fevereiro", "Março", "Abril",
        "Maio", "Junho", "Julho", "Agosto",
        "Setembro", "Outubro", "Novembro", "Dezembro"
    ]

    nome_mes = f"{nomes_meses[agora.month - 1]} de {agora.year}"

    pdf = gerar_pdf_relatorio(nome_mes, tarefas)

    return send_file(
        pdf,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"relatorio_{agora.strftime('%Y_%m')}.pdf"
    )

@app.route("/api/fechamento", methods=["POST"])
def fechar_mes():
    dados = request.get_json(silent=True) or {}

    if dados.get("confirmar") is not True:
        return {
            "erro": "É necessário confirmar o fechamento."
        }, 400

    conexao = conectar_banco()

    try:
        conexao.execute("BEGIN IMMEDIATE")

        agora = datetime.now()
        mes_referencia = agora.strftime("%Y-%m")

        nomes_meses = [
            "Janeiro", "Fevereiro", "Março", "Abril",
            "Maio", "Junho", "Julho", "Agosto",
            "Setembro", "Outubro", "Novembro", "Dezembro"
        ]

        nome_mes = f"{nomes_meses[agora.month - 1]} de {agora.year}"

        existente = conexao.execute("""
            SELECT mes_referencia
            FROM meses_arquivados
            WHERE mes_referencia = ?
        """, (mes_referencia,)).fetchone()

        if existente:
            conexao.rollback()
            return {"erro": "Este mês já foi fechado."}, 409

        tarefas = conexao.execute("""
            SELECT prazo, status
            FROM tarefas
        """).fetchall()

        total = len(tarefas)
        concluidas = 0
        atrasadas = 0
        andamento = 0

        for tarefa in tarefas:
            if tarefa["status"] == "concluido":
                concluidas += 1
                continue

            prazo = datetime.fromisoformat(
                str(tarefa["prazo"]).replace("Z", "+00:00")
            )

            if prazo.tzinfo:
                prazo = prazo.replace(tzinfo=None)

            if prazo < agora:
                atrasadas += 1
            else:
                andamento += 1

        conexao.execute("""
            INSERT INTO meses_arquivados (
                mes_referencia,
                nome_mes,
                total_tarefas,
                concluidas,
                andamento,
                atrasadas,
                fechado_em
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            mes_referencia,
            nome_mes,
            total,
            concluidas,
            andamento,
            atrasadas,
            agora.isoformat()
        ))

        # Arquivos anexados também são apagados (não guardamos histórico).
        arquivos = [
            a["arquivo"] for a in
            conexao.execute("SELECT arquivo FROM anexos").fetchall()
        ]
        conexao.execute("DELETE FROM comentarios_anexo")
        conexao.execute("DELETE FROM anexos")

        # Exclui primeiro os alertas relacionados às tarefas.
        conexao.execute("DELETE FROM alertas_enviados")

        # Depois exclui todas as tarefas operacionais.
        conexao.execute("DELETE FROM tarefas")

        conexao.commit()

        # Só remove do disco depois que o banco confirmou.
        remover_arquivos(arquivos)

        return {
            "mensagem": "Mês fechado e tarefas removidas.",
            "resumo": {
                "mes": nome_mes,
                "total": total,
                "concluidas": concluidas,
                "andamento": andamento,
                "atrasadas": atrasadas
            }
        }

    except Exception as erro:
        conexao.rollback()
        return {"erro": str(erro)}, 500

    finally:
        conexao.close()

@app.route("/api/tarefas", methods=["POST"])
def cadastrar_tarefa_api():
    dados = request.get_json(silent=True)

    if not isinstance(dados, dict):
        return {"erro": "Informe os dados da tarefa."}, 400

    titulo = texto(dados, "titulo")
    prazo = texto(dados, "prazo")
    observacao = texto(dados, "observacao")

    try:
        conta_id = int(dados.get("conta_id"))
        profissional_id = int(dados.get("profissional_id"))
        servico_id = int(dados.get("servico_id"))
    except (TypeError, ValueError):
        return {
            "erro": "Selecione um cliente, profissional e serviço válidos."
        }, 400

    if not titulo or not prazo:
        return {"erro": "Informe o título e o prazo da tarefa."}, 400

    conexao = conectar_banco()
    try:
        conta = conexao.execute(
            "SELECT id FROM contas WHERE id = ?", (conta_id,)
        ).fetchone()

        profissional = conexao.execute(
            "SELECT id FROM profissionais WHERE id = ?",
            (profissional_id,)
        ).fetchone()

        servico = conexao.execute(
            "SELECT id FROM servicos WHERE id = ?", (servico_id,)
        ).fetchone()

        if not conta or not profissional or not servico:
            return {
                "erro": "Cliente, profissional ou serviço não encontrado."
            }, 400

        cursor = conexao.execute("""
            INSERT INTO tarefas
                (conta_id, profissional_id, titulo, prazo,
                 status, observacao, servico_id)
            VALUES (?, ?, ?, ?, 'andamento', ?, ?)
        """, (
            conta_id,
            profissional_id,
            titulo,
            prazo,
            observacao,
            servico_id
        ))

        conexao.commit()

        return {
            "id": cursor.lastrowid,
            "mensagem": "Tarefa cadastrada com sucesso!"
        }, 201

    except sqlite3.IntegrityError:
        conexao.rollback()
        return {"erro": "Não foi possível cadastrar a tarefa."}, 400
    finally:
        conexao.close()

@app.route("/api/tarefas/<int:tarefa_id>/status", methods=["PATCH"])
def atualizar_status_tarefa_api(tarefa_id):
    dados = request.get_json(silent=True)

    if not isinstance(dados, dict):
        return {"erro": "Informe o novo status."}, 400

    status = texto(dados, "status").strip().lower()
    status_validos = {"andamento", "concluido"}

    if status not in status_validos:
        return {
        "erro": f"Status inválido: {status!r}"
    }, 400
    conexao = conectar_banco()
    try:
        tarefa = conexao.execute(
            "SELECT id FROM tarefas WHERE id = ?",
            (tarefa_id,)
        ).fetchone()

        if not tarefa:
            return {"erro": "Tarefa não encontrada."}, 404

        conexao.execute(
            "UPDATE tarefas SET status = ? WHERE id = ?",
            (status, tarefa_id)
        )
        conexao.commit()

        return {
            "mensagem": "Status atualizado com sucesso!",
            "id": tarefa_id,
            "status": status
        }

    finally:
        conexao.close()

@app.route("/api/tarefas/<int:tarefa_id>/observacao", methods=["PATCH"])
def atualizar_observacao_tarefa_api(tarefa_id):
    dados = request.get_json(silent=True)

    if not isinstance(dados, dict):
        return {"erro": "Informe a observação."}, 400

    observacao = dados.get("observacao")

    if not isinstance(observacao, str):
        return {"erro": "A observação deve ser um texto."}, 400

    conexao = conectar_banco()
    try:
        tarefa = conexao.execute(
            "SELECT id FROM tarefas WHERE id = ?",
            (tarefa_id,)
        ).fetchone()

        if not tarefa:
            return {"erro": "Tarefa não encontrada."}, 404

        conexao.execute(
            "UPDATE tarefas SET observacao = ? WHERE id = ?",
            (observacao.strip(), tarefa_id)
        )
        conexao.commit()

        return {
            "mensagem": "Observação salva com sucesso!",
            "id": tarefa_id
        }

    finally:
        conexao.close()

@app.route("/api/tarefas/<int:tarefa_id>", methods=["PATCH"])
def editar_tarefa_api(tarefa_id):
    dados = request.get_json()

    campos = [
        "conta_id",
        "profissional_id",
        "servico_id",
        "titulo",
        "prazo",
        "observacao",
    ]

    if not dados or any(campo not in dados for campo in campos):
        return {"erro": "Preencha todos os campos obrigatórios."}, 400

    conexao = conectar_banco()

    try:
        tarefa = conexao.execute(
            "SELECT id FROM tarefas WHERE id = ?",
            (tarefa_id,),
        ).fetchone()

        if not tarefa:
            return {"erro": "Tarefa não encontrada."}, 404

        conexao.execute(
            """
            UPDATE tarefas
            SET conta_id = ?,
                profissional_id = ?,
                servico_id = ?,
                titulo = ?,
                prazo = ?,
                observacao = ?
            WHERE id = ?
            """,
            (
                dados["conta_id"],
                dados["profissional_id"],
                dados["servico_id"],
                dados["titulo"],
                dados["prazo"],
                dados["observacao"],
                tarefa_id,
            ),
        )

        conexao.commit()

        return {
            "mensagem": "Tarefa atualizada com sucesso!",
            "id": tarefa_id,
        }

    finally:
        conexao.close()

@app.route("/api/tarefas/<int:tarefa_id>", methods=["DELETE"])
def excluir_tarefa_api(tarefa_id):
    conexao = conectar_banco()
    try:
        tarefa = conexao.execute(
            "SELECT id FROM tarefas WHERE id = ?",
            (tarefa_id,)
        ).fetchone()

        if not tarefa:
            return {"erro": "Tarefa não encontrada."}, 404

        arquivos = [
            a["arquivo"] for a in conexao.execute(
                "SELECT arquivo FROM anexos WHERE tarefa_id = ?",
                (tarefa_id,)
            ).fetchall()
        ]

        conexao.execute(
            "DELETE FROM comentarios_anexo WHERE tarefa_id = ?", (tarefa_id,)
        )
        conexao.execute(
            "DELETE FROM anexos WHERE tarefa_id = ?", (tarefa_id,)
        )
        conexao.execute(
            "DELETE FROM alertas_enviados WHERE tarefa_id = ?", (tarefa_id,)
        )
        conexao.execute(
            "DELETE FROM tarefas WHERE id = ?",
            (tarefa_id,)
        )
        conexao.commit()

        remover_arquivos(arquivos)

        return {
            "mensagem": "Tarefa excluída com sucesso!",
            "id": tarefa_id
        }

    finally:
        conexao.close()

# ===== ANEXOS: página do profissional =====
def resposta_anexos_profissional(conexao, tarefa_id, profissional_id, mensagem,
                                 codigo=200):
    anexos = anexos_das_tarefas(
        conexao, [tarefa_id], profissional_id
    )[tarefa_id]
    return {"mensagem": mensagem, "anexos": anexos}, codigo

@app.route(
    "/api/profissional/<token>/tarefas/<int:tarefa_id>/anexos",
    methods=["POST"]
)
def enviar_anexos_profissional(token, tarefa_id):
    conexao = conectar_banco()
    try:
        profissional = profissional_por_token(conexao, token)
        if not profissional:
            return {"erro": "Acesso inválido ou desativado."}, 404

        tarefa = conexao.execute("""
            SELECT id FROM tarefas
            WHERE id = ? AND profissional_id = ?
        """, (tarefa_id, profissional["id"])).fetchone()

        if not tarefa:
            return {"erro": "Tarefa não encontrada."}, 404

        novos, erro = salvar_anexos(
            conexao, tarefa_id, "profissional",
            profissional["id"], profissional["nome"]
        )
        if erro:
            return {"erro": erro}, 400

        return resposta_anexos_profissional(
            conexao, tarefa_id, profissional["id"],
            f"{len(novos)} arquivo(s) enviado(s) para aprovação!", 201
        )
    finally:
        conexao.close()

@app.route(
    "/api/profissional/<token>/anexos/<int:anexo_id>/versao",
    methods=["POST"]
)
def nova_versao_profissional(token, anexo_id):
    conexao = conectar_banco()
    try:
        profissional = profissional_por_token(conexao, token)
        if not profissional:
            return {"erro": "Acesso inválido ou desativado."}, 404

        anexo = anexo_do_profissional(conexao, anexo_id, profissional["id"])
        if not anexo or not anexo["atual"]:
            return {"erro": "Arquivo não encontrado."}, 404

        if not anexo_para_dict(anexo, profissional["id"])["pode_nova_versao"]:
            return {
                "erro": "Não é possível enviar nova versão deste arquivo."
            }, 403

        _, erro = salvar_anexos(
            conexao, anexo["tarefa_id"], "profissional",
            profissional["id"], profissional["nome"], substitui=anexo
        )
        if erro:
            return {"erro": erro}, 400

        return resposta_anexos_profissional(
            conexao, anexo["tarefa_id"], profissional["id"],
            "Nova versão enviada para aprovação!", 201
        )
    finally:
        conexao.close()

@app.route(
    "/api/profissional/<token>/anexos/<int:anexo_id>/comentarios",
    methods=["POST"]
)
def comentar_anexo_profissional(token, anexo_id):
    texto_comentario = texto_do_corpo("texto", LIMITE_COMENTARIO)
    if not texto_comentario:
        return {"erro": "Escreva um comentário."}, 400

    conexao = conectar_banco()
    try:
        profissional = profissional_por_token(conexao, token)
        if not profissional:
            return {"erro": "Acesso inválido ou desativado."}, 404

        anexo = anexo_do_profissional(conexao, anexo_id, profissional["id"])
        if not anexo:
            return {"erro": "Arquivo não encontrado."}, 404

        registrar_comentario(
            conexao, anexo, "profissional", profissional["id"],
            profissional["nome"], texto_comentario
        )
        conexao.commit()

        return resposta_anexos_profissional(
            conexao, anexo["tarefa_id"], profissional["id"],
            "Comentário enviado!", 201
        )
    finally:
        conexao.close()

@app.route(
    "/api/profissional/<token>/anexos/<int:anexo_id>",
    methods=["GET"]
)
def baixar_anexo_profissional(token, anexo_id):
    conexao = conectar_banco()
    try:
        profissional = profissional_por_token(conexao, token)
        if not profissional:
            return {"erro": "Acesso inválido ou desativado."}, 404

        anexo = anexo_do_profissional(conexao, anexo_id, profissional["id"])
    finally:
        conexao.close()

    if not anexo:
        return {"erro": "Arquivo não encontrado."}, 404

    return resposta_download(anexo)

@app.route(
    "/api/profissional/<token>/anexos/<int:anexo_id>",
    methods=["DELETE"]
)
def excluir_anexo_profissional(token, anexo_id):
    conexao = conectar_banco()
    try:
        profissional = profissional_por_token(conexao, token)
        if not profissional:
            return {"erro": "Acesso inválido ou desativado."}, 404

        anexo = anexo_do_profissional(conexao, anexo_id, profissional["id"])
        if not anexo:
            return {"erro": "Arquivo não encontrado."}, 404

        if not anexo_para_dict(anexo, profissional["id"])["pode_excluir"]:
            return {
                "erro": "Você só pode excluir arquivos seus que ainda "
                        "não foram aprovados."
            }, 403

        arquivos = excluir_grupo_anexo(conexao, anexo["grupo_id"] or anexo["id"])
        conexao.commit()
    finally:
        conexao.close()

    remover_arquivos(arquivos)
    return {"mensagem": "Arquivo excluído."}

# ===== ANEXOS: gestão =====
@app.route("/api/tarefas/<int:tarefa_id>/anexos", methods=["GET"])
def listar_anexos_tarefa(tarefa_id):
    conexao = conectar_banco()
    try:
        anexos = anexos_das_tarefas(conexao, [tarefa_id])[tarefa_id]
        return {"anexos": anexos, **configuracao_upload()}
    finally:
        conexao.close()

@app.route("/api/tarefas/<int:tarefa_id>/anexos", methods=["POST"])
def enviar_anexos_admin(tarefa_id):
    conexao = conectar_banco()
    try:
        tarefa = conexao.execute(
            "SELECT id FROM tarefas WHERE id = ?", (tarefa_id,)
        ).fetchone()

        if not tarefa:
            return {"erro": "Tarefa não encontrada."}, 404

        novos, erro = salvar_anexos(
            conexao, tarefa_id, "admin",
            session.get("admin_id"),
            session.get("admin_nome") or NOME_ADMIN_PRINCIPAL
        )
        if erro:
            return {"erro": erro}, 400

        return {
            "mensagem": f"{len(novos)} arquivo(s) enviado(s)!",
            "anexos": anexos_das_tarefas(conexao, [tarefa_id])[tarefa_id]
        }, 201
    finally:
        conexao.close()

@app.route("/api/anexos/<int:anexo_id>/avaliar", methods=["POST"])
def avaliar_anexo(anexo_id):
    dados = request.get_json(silent=True) or {}
    acao = dados.get("acao")
    comentario = texto_do_corpo("comentario", LIMITE_COMENTARIO)

    if acao not in {"aprovar", "ajuste"}:
        return {"erro": "Ação inválida."}, 400

    if acao == "ajuste" and not comentario:
        return {"erro": "Descreva o ajuste necessário."}, 400

    conexao = conectar_banco()
    try:
        anexo = conexao.execute(
            "SELECT * FROM anexos WHERE id = ?", (anexo_id,)
        ).fetchone()

        if not anexo or not anexo["atual"]:
            return {"erro": "Arquivo não encontrado ou desatualizado."}, 404

        if anexo["status_aprovacao"] == "referencia":
            return {"erro": "Arquivos de referência não passam por aprovação."}, 400

        novo_status = "aprovado" if acao == "aprovar" else "ajuste"

        conexao.execute(
            "UPDATE anexos SET status_aprovacao = ? WHERE id = ?",
            (novo_status, anexo_id)
        )
        registrar_comentario(
            conexao, anexo, "admin", session.get("admin_id"),
            session.get("admin_nome") or NOME_ADMIN_PRINCIPAL,
            comentario, novo_status
        )
        conexao.commit()

        return {
            "mensagem": "Aprovado!" if acao == "aprovar" else "Ajuste solicitado.",
            "status": novo_status
        }
    finally:
        conexao.close()

@app.route("/api/anexos/<int:anexo_id>/comentarios", methods=["POST"])
def comentar_anexo_admin(anexo_id):
    texto_comentario = texto_do_corpo("texto", LIMITE_COMENTARIO)
    if not texto_comentario:
        return {"erro": "Escreva um comentário."}, 400

    conexao = conectar_banco()
    try:
        anexo = conexao.execute(
            "SELECT * FROM anexos WHERE id = ?", (anexo_id,)
        ).fetchone()

        if not anexo:
            return {"erro": "Arquivo não encontrado."}, 404

        registrar_comentario(
            conexao, anexo, "admin", session.get("admin_id"),
            session.get("admin_nome") or NOME_ADMIN_PRINCIPAL,
            texto_comentario
        )
        conexao.commit()
        return {"mensagem": "Comentário enviado!"}, 201
    finally:
        conexao.close()

@app.route("/api/anexos/<int:anexo_id>", methods=["GET"])
def baixar_anexo_admin(anexo_id):
    conexao = conectar_banco()
    try:
        anexo = conexao.execute(
            "SELECT * FROM anexos WHERE id = ?", (anexo_id,)
        ).fetchone()
    finally:
        conexao.close()

    if not anexo:
        return {"erro": "Arquivo não encontrado."}, 404

    return resposta_download(anexo)

@app.route("/api/anexos/<int:anexo_id>", methods=["DELETE"])
def excluir_anexo_admin(anexo_id):
    conexao = conectar_banco()
    try:
        anexo = conexao.execute(
            "SELECT * FROM anexos WHERE id = ?", (anexo_id,)
        ).fetchone()

        if not anexo:
            return {"erro": "Arquivo não encontrado."}, 404

        arquivos = excluir_grupo_anexo(conexao, anexo["grupo_id"] or anexo["id"])
        conexao.commit()
    finally:
        conexao.close()

    remover_arquivos(arquivos)
    return {"mensagem": "Arquivo excluído."}

# ===== ADMINISTRADORES =====
@app.route("/api/admin/sessao", methods=["GET"])
def sessao_admin():
    return {
        "id": session.get("admin_id"),
        "nome": session.get("admin_nome") or NOME_ADMIN_PRINCIPAL,
        "principal": session.get("admin_id") is None,
        **configuracao_upload(),
    }

@app.route("/api/administradores", methods=["GET"])
def listar_administradores():
    conexao = conectar_banco()
    try:
        admins = conexao.execute("""
            SELECT id, nome, access_token, criado_em
            FROM administradores
            WHERE ativo = 1
            ORDER BY nome
        """).fetchall()

        base = request.host_url.rstrip("/")

        return {
            "principal": NOME_ADMIN_PRINCIPAL,
            "administradores": [
                {
                    "id": a["id"],
                    "nome": a["nome"],
                    "criado_em": a["criado_em"],
                    "link": f"{base}/admin/{a['access_token']}",
                }
                for a in admins
            ]
        }
    finally:
        conexao.close()

@app.route("/api/administradores", methods=["POST"])
def cadastrar_administrador():
    dados = request.get_json(silent=True)
    nome = texto(dados, "nome") if isinstance(dados, dict) else ""

    if not nome:
        return {"erro": "Informe o nome do administrador."}, 400

    conexao = conectar_banco()
    try:
        cursor = conexao.execute("""
            INSERT INTO administradores (nome, access_token, criado_em)
            VALUES (?, ?, ?)
        """, (
            nome,
            secrets.token_urlsafe(32),
            datetime.now().isoformat(timespec="seconds")
        ))
        conexao.commit()

        return {
            "id": cursor.lastrowid,
            "mensagem": "Administrador cadastrado com sucesso!"
        }, 201
    finally:
        conexao.close()

@app.route(
    "/api/administradores/<int:admin_id>/desativar",
    methods=["PATCH"]
)
def desativar_administrador(admin_id):
    if session.get("admin_id") == admin_id:
        return {"erro": "Você não pode remover o seu próprio acesso."}, 400

    return alterar_ativo("administradores", admin_id, 0)

# Prepara/atualiza o banco ao carregar o app (local ou PythonAnywhere).
preparar_banco()

if __name__ == "__main__":
    preparar_tabela_alertas()
    preparar_cadastros_ativos()
    preparar_tabela_meses()
    preparar_tokens_profissionais()

    app.run(debug=True)

    agendador = BackgroundScheduler()
    agendador.add_job(
        verificar_tarefas_vencidas,
        "interval",
        minutes=1,
        id="verificar_prazos",
        max_instances=1,
        coalesce=True,
    )
    agendador.start()

    try:
        app.run(debug=True, use_reloader=False)
    finally:
        agendador.shutdown(wait=False)

import csv
import json
import sqlite3
import threading
import webbrowser
from datetime import datetime
from io import BytesIO, StringIO
from pathlib import Path

try:
    import serial
except Exception:
    serial = None

from flask import Flask, flash, jsonify, redirect, render_template, request, send_file, url_for
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import or_


# =============================================================================
# CONFIGURACAO INICIAL DO SISTEMA
# =============================================================================
# PASTA_BASE aponta para a pasta do projeto.
# PASTA_INSTANCIA guarda arquivos criados pelo sistema, como o banco SQLite.
PASTA_BASE = Path(__file__).resolve().parent
PASTA_INSTANCIA = PASTA_BASE / "instancia"
PASTA_INSTANCIA.mkdir(exist_ok=True)

# Configura o Flask para usar as pastas locais de paginas e arquivos estaticos.
app = Flask(
    __name__,
    template_folder="paginas",
    static_folder="arquivos_estaticos",
    instance_path=str(PASTA_INSTANCIA),
)

# Configura o banco SQLite e opcoes basicas do Flask.
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///banco_de_dados.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SECRET_KEY"] = "troque_por_uma_chave_secreta_segura"

db = SQLAlchemy(app)

# Formas de pagamento exibidas na tela de venda.
FORMAS_PAGAMENTO = [
    "Dinheiro",
    "Pix",
    "Cartão de débito",
    "Cartão de crédito",
    "Vale alimentação/refeição",
]


# =============================================================================
# MODELOS DO BANCO DE DADOS
# =============================================================================
# Cada classe abaixo vira uma tabela no SQLite.
class Produto(db.Model):
    __tablename__ = "produto"

    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(120), nullable=False)
    codigo = db.Column(db.String(64))
    categoria = db.Column(db.String(80))
    preco = db.Column(db.Float, nullable=False, default=0.0)
    quantidade = db.Column(db.Float, nullable=False, default=0.0)
    estoque_minimo = db.Column(db.Float, nullable=False, default=5.0)
    unidade_venda = db.Column(db.String(12), nullable=False, default="un")
    codigo_gerado = db.Column(db.Boolean, nullable=False, default=False)
    perecivel = db.Column(db.Boolean, nullable=False, default=False)
    itens_venda = db.relationship("ItemVenda", backref="produto", lazy=True)


# EntradaEstoque registra quando uma quantidade nova entra no estoque.
class EntradaEstoque(db.Model):
    __tablename__ = "entrada_estoque"

    id = db.Column(db.Integer, primary_key=True)
    produto_id = db.Column(db.Integer, db.ForeignKey("produto.id"), nullable=False)
    quantidade = db.Column(db.Float, nullable=False)
    estoque_antes = db.Column(db.Float, nullable=False)
    estoque_depois = db.Column(db.Float, nullable=False)
    criada_em = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    produto = db.relationship("Produto", backref=db.backref("entradas_estoque", lazy=True))


# Venda guarda o cabecalho da venda: data, total, CPF e forma de pagamento.
class Venda(db.Model):
    __tablename__ = "venda"

    id = db.Column(db.Integer, primary_key=True)
    criada_em = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    total = db.Column(db.Float, nullable=False, default=0.0)
    cpf_nota = db.Column(db.String(20))
    forma_pagamento = db.Column(db.String(40), nullable=False, default="Não informado")
    dinheiro_recebido = db.Column(db.Float)
    troco = db.Column(db.Float)
    itens = db.relationship("ItemVenda", backref="venda", lazy=True, cascade="all, delete-orphan")


# ItemVenda guarda cada produto ou item avulso vendido dentro de uma venda.
class ItemVenda(db.Model):
    __tablename__ = "item_venda"

    id = db.Column(db.Integer, primary_key=True)
    venda_id = db.Column(db.Integer, db.ForeignKey("venda.id"), nullable=False)
    produto_id = db.Column(db.Integer, db.ForeignKey("produto.id"), nullable=True)
    nome_avulso = db.Column(db.String(120))
    quantidade = db.Column(db.Float, nullable=False)
    preco_unitario = db.Column(db.Float, nullable=False)


# =============================================================================
# FILTROS E FORMATADORES USADOS NAS PAGINAS
# =============================================================================
# Filtro Jinja: mostra valores monetarios no formato brasileiro.
@app.template_filter("moeda")
def moeda(valor):
    return f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


# Formata dinheiro para textos gerados no Python, como cupom da impressora.
def formatar_moeda(valor):
    return f"R$ {float(valor or 0):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


# Converte quantidades para texto limpo, sem zeros desnecessarios.
def formatar_quantidade(valor):
    numero = float(valor or 0)
    if numero.is_integer():
        return str(int(numero))
    return f"{numero:.3f}".rstrip("0").rstrip(".").replace(".", ",")


# Filtro Jinja: mostra quantidade formatada nas paginas HTML.
@app.template_filter("quantidade")
def quantidade(valor):
    return formatar_quantidade(valor)


# Define o texto curto da unidade exibida ao usuario.
def rotulo_unidade(unidade):
    return "kg" if unidade == "kg" else "un."


# Filtro Jinja: mostra "kg" ou "un." nas paginas.
@app.template_filter("unidade_label")
def unidade_label(unidade):
    return rotulo_unidade(unidade)


# Garante que qualquer valor diferente de "kg" seja tratado como unidade.
def normalizar_unidade(unidade):
    return "kg" if unidade == "kg" else "un"


# Le numeros digitados com virgula ou ponto e converte para float.
def ler_float(valor):
    if not valor:
        return 0.0
    valor = valor.strip()
    if "," in valor and "." in valor:
        valor = valor.replace(".", "").replace(",", ".")
    elif "," in valor:
        valor = valor.replace(",", ".")
    return float(valor)


# Quantidade usa a mesma leitura de numero, mas recebe qualquer valor.
def ler_quantidade(valor):
    return ler_float(str(valor or "0"))


# Le numero inteiro de campos opcionais.
def ler_inteiro(valor):
    if not valor:
        return 0
    return int(valor)


# Lista produtos cuja quantidade chegou no estoque minimo.
def produtos_em_alerta():
    return Produto.query.filter(Produto.quantidade <= Produto.estoque_minimo).order_by(Produto.quantidade.asc()).all()


# Converte data do formulario HTML para objeto de data do Python.
def ler_data(valor):
    if not valor:
        return None
    try:
        return datetime.strptime(valor, "%Y-%m-%d").date()
    except ValueError:
        return None


# Monta o dicionario de filtros que vem da tela de relatorios de vendas.
def filtros_vendas_do_request():
    return {
        "data": request.args.get("data", "").strip(),
        "hora_inicio": request.args.get("hora_inicio", "").strip(),
        "hora_fim": request.args.get("hora_fim", "").strip(),
        "preco_min": request.args.get("preco_min", "").strip(),
        "preco_max": request.args.get("preco_max", "").strip(),
        "busca": request.args.get("busca", "").strip(),
        "perecivel": request.args.get("perecivel", "").strip(),
        "pagamento": request.args.get("pagamento", "").strip(),
    }


# Aplica os filtros de vendas e retorna a lista pronta para exibir.
def vendas_filtradas():
    consulta = Venda.query
    filtros = filtros_vendas_do_request()

    if filtros["data"]:
        consulta = consulta.filter(db.func.date(Venda.criada_em) == filtros["data"])
    if filtros["hora_inicio"]:
        consulta = consulta.filter(db.func.time(Venda.criada_em) >= f"{filtros['hora_inicio']}:00")
    if filtros["hora_fim"]:
        consulta = consulta.filter(db.func.time(Venda.criada_em) <= f"{filtros['hora_fim']}:59")
    if filtros["preco_min"]:
        consulta = consulta.filter(Venda.total >= ler_float(filtros["preco_min"]))
    if filtros["preco_max"]:
        consulta = consulta.filter(Venda.total <= ler_float(filtros["preco_max"]))
    if filtros["pagamento"]:
        consulta = consulta.filter(Venda.forma_pagamento == filtros["pagamento"])

    lista_vendas = consulta.order_by(Venda.criada_em.desc()).all()
    if filtros["busca"]:
        termo = filtros["busca"].lower()
        lista_vendas = [venda for venda in lista_vendas if termo in texto_itens(venda).lower()]
    if filtros["perecivel"] in ["sim", "nao"]:
        esperado = filtros["perecivel"] == "sim"
        lista_vendas = [
            venda for venda in lista_vendas
            if any(item.produto and bool(item.produto.perecivel) == esperado for item in venda.itens)
        ]

    return lista_vendas, filtros


# Monta os filtros usados no quadro de estoque baixo.
def filtros_estoque_alerta_do_request():
    return {
        "busca": request.args.get("estoque_busca", "").strip(),
        "categoria": request.args.get("estoque_categoria", "").strip(),
        "perecivel": request.args.get("estoque_perecivel", "").strip(),
    }


# Aplica filtros na lista de produtos abaixo do estoque minimo.
def produtos_alerta_filtrados():
    filtros = filtros_estoque_alerta_do_request()
    consulta = Produto.query.filter(Produto.quantidade <= Produto.estoque_minimo)

    if filtros["busca"]:
        termo = f"%{filtros['busca']}%"
        consulta = consulta.filter(or_(Produto.nome.ilike(termo), Produto.codigo.ilike(termo)))
    if filtros["categoria"]:
        consulta = consulta.filter(Produto.categoria == filtros["categoria"])
    if filtros["perecivel"] in ["sim", "nao"]:
        consulta = consulta.filter(Produto.perecivel.is_(filtros["perecivel"] == "sim"))

    return consulta.order_by(Produto.quantidade.asc(), Produto.nome.asc()).all(), filtros


# Monta os filtros do historico de entradas de estoque.
def filtros_entradas_do_request():
    return {
        "data": request.args.get("entrada_data", "").strip(),
        "busca": request.args.get("entrada_busca", "").strip(),
        "quantidade_min": request.args.get("entrada_quantidade_min", "").strip(),
        "quantidade_max": request.args.get("entrada_quantidade_max", "").strip(),
    }


# Aplica filtros nas entradas de estoque.
def entradas_filtradas():
    filtros = filtros_entradas_do_request()
    consulta = EntradaEstoque.query.join(Produto)

    if filtros["data"]:
        consulta = consulta.filter(db.func.date(EntradaEstoque.criada_em) == filtros["data"])
    if filtros["busca"]:
        termo = f"%{filtros['busca']}%"
        consulta = consulta.filter(or_(Produto.nome.ilike(termo), Produto.codigo.ilike(termo)))
    if filtros["quantidade_min"]:
        consulta = consulta.filter(EntradaEstoque.quantidade >= ler_quantidade(filtros["quantidade_min"]))
    if filtros["quantidade_max"]:
        consulta = consulta.filter(EntradaEstoque.quantidade <= ler_quantidade(filtros["quantidade_max"]))

    return consulta.order_by(EntradaEstoque.criada_em.desc()).all(), filtros


# Lista categorias cadastradas para preencher filtros e selects.
def categorias_cadastradas():
    linhas = (
        db.session.query(Produto.categoria)
        .filter(Produto.categoria.isnot(None), Produto.categoria != "")
        .distinct()
        .order_by(Produto.categoria)
        .all()
    )
    return [linha[0] for linha in linhas]


# Retorna produtos avulsos ja cadastrados, usados na tela de venda.
def produtos_avulsos_cadastrados():
    return (
        Produto.query
        .filter(Produto.codigo_gerado.is_(True))
        .order_by(Produto.codigo.cast(db.Integer).asc(), Produto.nome.asc())
        .all()
    )


# Gera o proximo codigo numerico para item avulso.
def proximo_codigo_avulso():
    codigos = []
    for codigo, in db.session.query(Produto.codigo).filter(Produto.codigo.isnot(None), Produto.codigo != "").all():
        codigo_texto = str(codigo).strip()
        if codigo_texto.isdigit() and len(codigo_texto) <= 6:
            codigos.append(int(codigo_texto))
    proximo = (max(codigos) + 1) if codigos else 1
    while Produto.query.filter_by(codigo=str(proximo)).first():
        proximo += 1
    return str(proximo)


# Decide se a categoria vem de um select existente ou de uma categoria nova.
def categoria_do_formulario():
    nova_categoria = request.form.get("categoria_nova", "").strip()
    if nova_categoria:
        return nova_categoria
    return request.form.get("categoria", "").strip()


# =============================================================================
# PREPARACAO E MIGRACAO DO BANCO
# =============================================================================
# Cria as tabelas e adiciona colunas novas quando um banco antigo e aberto.
def preparar_banco():
    db.create_all()

    caminho_banco = PASTA_INSTANCIA / "banco_de_dados.db"
    conexao = sqlite3.connect(caminho_banco)
    try:
        colunas_produto = [linha[1] for linha in conexao.execute("PRAGMA table_info(produto)").fetchall()]
        if "estoque_minimo" not in colunas_produto:
            conexao.execute("ALTER TABLE produto ADD COLUMN estoque_minimo INTEGER NOT NULL DEFAULT 5")
        if "perecivel" not in colunas_produto:
            conexao.execute("ALTER TABLE produto ADD COLUMN perecivel INTEGER NOT NULL DEFAULT 0")
        if "unidade_venda" not in colunas_produto:
            conexao.execute("ALTER TABLE produto ADD COLUMN unidade_venda VARCHAR(12) NOT NULL DEFAULT 'un'")
        if "codigo_gerado" not in colunas_produto:
            conexao.execute("ALTER TABLE produto ADD COLUMN codigo_gerado INTEGER NOT NULL DEFAULT 0")

        colunas_venda = [linha[1] for linha in conexao.execute("PRAGMA table_info(venda)").fetchall()]
        if "cpf_nota" not in colunas_venda:
            conexao.execute("ALTER TABLE venda ADD COLUMN cpf_nota VARCHAR(20)")
        if "forma_pagamento" not in colunas_venda:
            conexao.execute("ALTER TABLE venda ADD COLUMN forma_pagamento VARCHAR(40) NOT NULL DEFAULT 'Não informado'")
        if "dinheiro_recebido" not in colunas_venda:
            conexao.execute("ALTER TABLE venda ADD COLUMN dinheiro_recebido FLOAT")
        if "troco" not in colunas_venda:
            conexao.execute("ALTER TABLE venda ADD COLUMN troco FLOAT")
        conexao.execute("UPDATE venda SET forma_pagamento = 'Não informado' WHERE forma_pagamento = 'Fiado'")

        colunas_item = conexao.execute("PRAGMA table_info(item_venda)").fetchall()
        nomes_item = [linha[1] for linha in colunas_item]
        produto_id_info = next((linha for linha in colunas_item if linha[1] == "produto_id"), None)
        produto_id_obrigatorio = bool(produto_id_info and produto_id_info[3])
        if "nome_avulso" not in nomes_item or produto_id_obrigatorio:
            conexao.execute("PRAGMA foreign_keys=OFF")
            conexao.execute(
                """
                CREATE TABLE item_venda_novo (
                    id INTEGER NOT NULL,
                    venda_id INTEGER NOT NULL,
                    produto_id INTEGER,
                    nome_avulso VARCHAR(120),
                    quantidade INTEGER NOT NULL,
                    preco_unitario FLOAT NOT NULL,
                    PRIMARY KEY (id),
                    FOREIGN KEY(venda_id) REFERENCES venda (id),
                    FOREIGN KEY(produto_id) REFERENCES produto (id)
                )
                """
            )
            conexao.execute(
                """
                INSERT INTO item_venda_novo (id, venda_id, produto_id, nome_avulso, quantidade, preco_unitario)
                SELECT id, venda_id, produto_id, NULL, quantidade, preco_unitario
                FROM item_venda
                """
            )
            conexao.execute("DROP TABLE item_venda")
            conexao.execute("ALTER TABLE item_venda_novo RENAME TO item_venda")
            conexao.execute("PRAGMA foreign_keys=ON")

        conexao.commit()
    finally:
        conexao.close()


# Antes de cada acesso ao sistema, garante que o banco ja foi preparado.
@app.before_request
def preparar_banco_antes_da_requisicao():
    if not app.config.get("BANCO_PREPARADO"):
        preparar_banco()
        app.config["BANCO_PREPARADO"] = True


# Monta o texto dos itens de uma venda para relatorios e CSV.
def texto_itens(venda):
    partes = []
    for item in venda.itens:
        unidade = rotulo_unidade(item.produto.unidade_venda) if item.produto else "un."
        partes.append(f"{formatar_quantidade(item.quantidade)} {unidade} {nome_item_venda(item)}")
    return ", ".join(partes)


# Retorna o nome correto de um item: produto cadastrado ou item avulso.
def nome_item_venda(item):
    if item.produto:
        return item.produto.nome
    return item.nome_avulso or "Item avulso"


# Converte Produto para JSON usado nas chamadas AJAX da interface.
def produto_para_json(produto):
    return {
        "id": produto.id,
        "nome": produto.nome,
        "codigo": produto.codigo or "",
        "categoria": produto.categoria or "",
        "preco": produto.preco,
        "quantidade": produto.quantidade,
        "estoque_minimo": produto.estoque_minimo,
        "unidade_venda": normalizar_unidade(produto.unidade_venda),
        "codigo_gerado": bool(produto.codigo_gerado),
        "perecivel": bool(produto.perecivel),
    }


# Envia dados comuns para todas as paginas, como alerta de estoque baixo.
@app.context_processor
def dados_globais():
    if not app.config.get("BANCO_PREPARADO"):
        return {"produtos_alerta_global": []}
    return {
        "produtos_alerta_global": produtos_em_alerta(),
    }


# =============================================================================
# ROTAS PRINCIPAIS
# =============================================================================
# "/" redireciona o usuario para a tela de caixa/vendas.
@app.route("/", methods=["GET", "POST"])
def inicio():
    return redirect(url_for("produtos"))


# =============================================================================
# ROTAS DE PRODUTOS E ESTOQUE
# =============================================================================
# Mostra a tela principal de estoque.
@app.route("/produtos")
def produtos():
    lista_produtos = Produto.query.order_by(Produto.nome).all()
    return render_template(
        "produtos.html",
        produtos=lista_produtos,
        produtos_avulsos=produtos_avulsos_cadastrados(),
        produtos_json=[produto_para_json(produto) for produto in lista_produtos],
        categorias=categorias_cadastradas(),
        proximo_codigo_avulso=proximo_codigo_avulso(),
    )


# Registra entrada de mercadoria no estoque.
@app.route("/estoque/entrada", methods=["POST"])
def registrar_entrada_estoque():
    produto_id = ler_inteiro(request.form.get("produto_id", "0"))
    quantidade = ler_quantidade(request.form.get("quantidade", "0"))
    produto = db.session.get(Produto, produto_id)

    if not produto:
        flash("Produto não encontrado.", "aviso")
        return redirect(url_for("produtos"))
    if quantidade <= 0:
        flash("Informe uma quantidade de entrada maior que zero.", "aviso")
        return redirect(url_for("produtos"))

    estoque_antes = produto.quantidade
    produto.quantidade += quantidade
    db.session.add(EntradaEstoque(
        produto_id=produto.id,
        quantidade=quantidade,
        estoque_antes=estoque_antes,
        estoque_depois=produto.quantidade,
    ))
    db.session.commit()
    flash(f"Entrada registrada: {formatar_quantidade(quantidade)} {rotulo_unidade(produto.unidade_venda)} de {produto.nome}.", "sucesso")
    return redirect(url_for("produtos"))


# Cadastra um novo produto.
@app.route("/produto/novo", methods=["GET", "POST"])
def adicionar_produto():
    requisicao_ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest"

    def responder_erro(mensagem):
        if requisicao_ajax:
            return jsonify({"sucesso": False, "mensagem": mensagem}), 400
        flash(mensagem, "aviso")
        return redirect(url_for("adicionar_produto"))

    if request.method == "POST":
        if requisicao_ajax:
            nome = request.form.get("nome", "").strip()
            codigo = request.form.get("codigo", "").strip()
            categoria = categoria_do_formulario()
            preco = ler_float(request.form.get("preco", "0"))
            quantidade = ler_quantidade(request.form.get("quantidade", "0"))
            estoque_minimo = ler_quantidade(request.form.get("estoque_minimo", "5"))
            unidade_venda = normalizar_unidade(request.form.get("unidade_venda", "un"))
            codigo_gerado = request.form.get("codigo_gerado") == "on"
            perecivel = request.form.get("perecivel") == "on"

            if not nome:
                return responder_erro("Informe o nome do produto.")
            if preco < 0 or quantidade < 0 or estoque_minimo < 0:
                return responder_erro("Preço, quantidade e estoque mínimo não podem ser negativos.")
            if codigo_gerado and not codigo:
                codigo = proximo_codigo_avulso()
            if codigo and Produto.query.filter_by(codigo=codigo).first():
                return responder_erro("Já existe produto cadastrado com este código.")

            produto = Produto(
                nome=nome,
                codigo=codigo,
                categoria=categoria,
                preco=preco,
                quantidade=quantidade,
                estoque_minimo=estoque_minimo,
                unidade_venda=unidade_venda,
                codigo_gerado=codigo_gerado,
                perecivel=perecivel,
            )
            db.session.add(produto)
            db.session.commit()
            return jsonify({"sucesso": True, "mensagem": "Produto cadastrado.", "produto": produto_para_json(produto)})

        nome = request.form.get("nome", "").strip()
        codigo = request.form.get("codigo", "").strip()
        categoria = categoria_do_formulario()
        preco = ler_float(request.form.get("preco", "0"))
        quantidade = ler_quantidade(request.form.get("quantidade", "0"))
        estoque_minimo = ler_quantidade(request.form.get("estoque_minimo", "5"))
        unidade_venda = normalizar_unidade(request.form.get("unidade_venda", "un"))
        codigo_gerado = request.form.get("codigo_gerado") == "on"
        perecivel = request.form.get("perecivel") == "on"

        if not nome:
            flash("Informe o nome do produto.", "aviso")
            return redirect(url_for("adicionar_produto"))
        if preco < 0 or quantidade < 0 or estoque_minimo < 0:
            flash("Preço, quantidade e estoque mínimo não podem ser negativos.", "aviso")
            return redirect(url_for("adicionar_produto"))
        if codigo_gerado and not codigo:
            codigo = proximo_codigo_avulso()
        if codigo and Produto.query.filter_by(codigo=codigo).first():
            flash("Já existe produto cadastrado com este código de barras.", "aviso")
            return redirect(url_for("adicionar_produto"))

        produto = Produto(
            nome=nome,
            codigo=codigo,
            categoria=categoria,
            preco=preco,
            quantidade=quantidade,
            estoque_minimo=estoque_minimo,
            unidade_venda=unidade_venda,
            codigo_gerado=codigo_gerado,
            perecivel=perecivel,
        )
        db.session.add(produto)
        db.session.commit()
        flash("Produto cadastrado.", "sucesso")
        return redirect(url_for("produtos"))

    return render_template("formulario_produto.html", produto=None, categorias=categorias_cadastradas())


# Edita um produto existente.
@app.route("/produto/<int:produto_id>/editar", methods=["GET", "POST"])
def editar_produto(produto_id):
    produto = Produto.query.get_or_404(produto_id)
    requisicao_ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest"

    def responder_erro(mensagem):
        if requisicao_ajax:
            return jsonify({"sucesso": False, "mensagem": mensagem}), 400
        flash(mensagem, "aviso")
        return redirect(url_for("editar_produto", produto_id=produto.id))

    if request.method == "POST":
        if requisicao_ajax:
            codigo = request.form.get("codigo", "").strip()
            produto_com_codigo = Produto.query.filter_by(codigo=codigo).first() if codigo else None
            if produto_com_codigo and produto_com_codigo.id != produto.id:
                return responder_erro("Já existe outro produto cadastrado com este código.")

            produto.nome = request.form.get("nome", "").strip()
            produto.codigo = codigo
            produto.categoria = categoria_do_formulario()
            produto.preco = ler_float(request.form.get("preco", "0"))
            produto.quantidade = ler_quantidade(request.form.get("quantidade", "0"))
            produto.estoque_minimo = ler_quantidade(request.form.get("estoque_minimo", "5"))
            produto.unidade_venda = normalizar_unidade(request.form.get("unidade_venda", "un"))
            produto.codigo_gerado = request.form.get("codigo_gerado") == "on"
            produto.perecivel = request.form.get("perecivel") == "on"

            if not produto.nome:
                return responder_erro("Informe o nome do produto.")
            if produto.preco < 0 or produto.quantidade < 0 or produto.estoque_minimo < 0:
                return responder_erro("Preço, quantidade e estoque mínimo não podem ser negativos.")

            db.session.commit()
            return jsonify({"sucesso": True, "mensagem": "Produto editado.", "produto": produto_para_json(produto)})

        codigo = request.form.get("codigo", "").strip()
        produto_com_codigo = Produto.query.filter_by(codigo=codigo).first() if codigo else None

        if produto_com_codigo and produto_com_codigo.id != produto.id:
            flash("Já existe outro produto cadastrado com este código de barras.", "aviso")
            return redirect(url_for("editar_produto", produto_id=produto.id))

        produto.nome = request.form.get("nome", "").strip()
        produto.codigo = codigo
        produto.categoria = categoria_do_formulario()
        produto.preco = ler_float(request.form.get("preco", "0"))
        produto.quantidade = ler_quantidade(request.form.get("quantidade", "0"))
        produto.estoque_minimo = ler_quantidade(request.form.get("estoque_minimo", "5"))
        produto.unidade_venda = normalizar_unidade(request.form.get("unidade_venda", "un"))
        produto.codigo_gerado = request.form.get("codigo_gerado") == "on"
        produto.perecivel = request.form.get("perecivel") == "on"

        if not produto.nome:
            flash("Informe o nome do produto.", "aviso")
            return redirect(url_for("editar_produto", produto_id=produto.id))
        if produto.preco < 0 or produto.quantidade < 0 or produto.estoque_minimo < 0:
            flash("Preço, quantidade e estoque mínimo não podem ser negativos.", "aviso")
            return redirect(url_for("editar_produto", produto_id=produto.id))

        db.session.commit()
        flash("Produto atualizado.", "sucesso")
        return redirect(url_for("produtos"))

    return render_template("formulario_produto.html", produto=produto, categorias=categorias_cadastradas())


# Remove uma categoria dos produtos que usam essa categoria.
@app.route("/categoria/excluir", methods=["POST"])
def excluir_categoria():
    categoria = request.form.get("categoria", "").strip()
    proximo = request.form.get("proximo") or url_for("adicionar_produto")

    if not categoria:
        flash("Informe a categoria para apagar.", "aviso")
        return redirect(proximo)

    produtos_atualizados = Produto.query.filter_by(categoria=categoria).all()
    for produto in produtos_atualizados:
        produto.categoria = ""

    db.session.commit()
    flash(f"Categoria '{categoria}' apagada de {len(produtos_atualizados)} produto(s).", "sucesso")
    return redirect(proximo)


# Exclui um produto e preserva o historico de vendas como item avulso.
@app.route("/produto/<int:produto_id>/excluir", methods=["POST"])
def excluir_produto(produto_id):
    produto = Produto.query.get_or_404(produto_id)
    requisicao_ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest"

    for item in produto.itens_venda:
        item.nome_avulso = item.nome_avulso or produto.nome
        item.produto_id = None
    EntradaEstoque.query.filter_by(produto_id=produto.id).delete()

    nome = produto.nome
    db.session.delete(produto)
    db.session.commit()
    if requisicao_ajax:
        return jsonify({"sucesso": True, "mensagem": f"Produto excluído: {nome}."})
    flash("Produto excluído.", "sucesso")
    return redirect(url_for("produtos"))


# =============================================================================
# APIS USADAS PELO JAVASCRIPT DAS TELAS
# =============================================================================
# Cadastra produto avulso via requisicao AJAX.
@app.route("/api/produtos/avulso", methods=["POST"])
def cadastrar_produto_avulso():
    dados = request.get_json() or {}
    nome = str(dados.get("nome", "")).strip()
    categoria = str(dados.get("categoria", "")).strip()
    preco = ler_float(str(dados.get("preco", "0")))
    quantidade = ler_quantidade(str(dados.get("quantidade", "0")))
    estoque_minimo = ler_quantidade(str(dados.get("estoque_minimo", "5")))
    unidade_venda = normalizar_unidade(dados.get("unidade_venda", "un"))
    perecivel = bool(dados.get("perecivel", False))

    if not nome:
        return jsonify({"sucesso": False, "mensagem": "Informe o nome do produto."}), 400
    if preco < 0 or quantidade < 0 or estoque_minimo < 0:
        return jsonify({"sucesso": False, "mensagem": "Preço, quantidade e estoque mínimo não podem ser negativos."}), 400

    produto = Produto(
        nome=nome,
        codigo=proximo_codigo_avulso(),
        categoria=categoria,
        preco=preco,
        quantidade=quantidade,
        estoque_minimo=estoque_minimo,
        unidade_venda=unidade_venda,
        codigo_gerado=True,
        perecivel=perecivel,
    )
    db.session.add(produto)
    db.session.commit()
    return jsonify({
        "sucesso": True,
        "mensagem": "Produto avulso cadastrado.",
        "produto": produto_para_json(produto),
        "proximo_codigo": proximo_codigo_avulso(),
    })


# Busca produto por codigo de barras.
@app.route("/api/produto/codigo/<codigo>")
def produto_por_codigo(codigo):
    produto = Produto.query.filter_by(codigo=codigo.strip()).first()
    if not produto:
        return jsonify({"encontrado": False}), 404
    return jsonify({"encontrado": True, "produto": produto_para_json(produto)})


# Importa itens lidos de XML de nota fiscal para o estoque.
@app.route("/api/estoque/importar-xml", methods=["POST"])
def importar_xml_estoque():
    dados = request.get_json()
    if not dados or "itens" not in dados:
        return jsonify({"sucesso": False, "mensagem": "Dados inválidos."}), 400

    itens = dados["itens"]
    total_novos = 0
    total_atualizados = 0

    try:
        for item in itens:
            if not item.get("importar", True):
                continue

            codigo = item.get("codigo", "").strip()
            nome = item.get("nome", "").strip()
            quantidade = ler_quantidade(str(item.get("quantidade", 0)))
            preco = ler_float(str(item.get("preco", 0)))
            categoria = item.get("categoria", "").strip()
            estoque_minimo = ler_quantidade(str(item.get("estoque_minimo", 5)))
            perecivel = bool(item.get("perecivel", False))

            if not nome:
                continue
            if quantidade <= 0:
                continue

            # Tenta encontrar produto existente por código de barras
            produto = None
            if codigo and codigo != "Sem Código" and codigo != "SEM GTIN":
                produto = Produto.query.filter_by(codigo=codigo).first()

            # Se não encontrou por código de barras, tenta por nome exato (ignora maiúsculas/minúsculas e espaços)
            if not produto:
                produto = Produto.query.filter(db.func.lower(db.func.trim(Produto.nome)) == nome.strip().lower()).first()

            if produto:
                # Atualiza produto existente
                estoque_antes = produto.quantidade
                produto.quantidade += quantidade

                # Se o produto no banco não tinha código, e agora veio um código de barras válido
                if not produto.codigo and codigo and codigo != "Sem Código" and codigo != "SEM GTIN":
                    # Só atualiza se esse código não estiver em uso por outro produto
                    if not Produto.query.filter_by(codigo=codigo).first():
                        produto.codigo = codigo

                # Se o usuário informou um preço de venda válido, atualiza
                if preco >= 0:
                    produto.preco = preco
                if categoria:
                    produto.categoria = categoria
                # Atualiza nome se foi modificado
                if nome and nome != "Nome não encontrado":
                    produto.nome = nome
                produto.estoque_minimo = estoque_minimo
                produto.perecivel = perecivel

                db.session.add(EntradaEstoque(
                    produto_id=produto.id,
                    quantidade=quantidade,
                    estoque_antes=estoque_antes,
                    estoque_depois=produto.quantidade,
                ))
                total_atualizados += 1
            else:
                # Cadastra novo produto
                novo_produto = Produto(
                    nome=nome,
                    codigo=codigo if (codigo and codigo != "Sem Código" and codigo != "SEM GTIN") else "",
                    categoria=categoria,
                    preco=preco if preco >= 0 else 0.0,
                    quantidade=quantidade,
                    estoque_minimo=estoque_minimo,
                    perecivel=perecivel,
                )
                db.session.add(novo_produto)
                db.session.flush()  # Para obter o ID gerado

                db.session.add(EntradaEstoque(
                    produto_id=novo_produto.id,
                    quantidade=quantidade,
                    estoque_antes=0,
                    estoque_depois=quantidade,
                ))
                total_novos += 1

        db.session.commit()
        
        # Cria mensagens flash para feedback visual
        if total_novos > 0 or total_atualizados > 0:
            flash(
                f"Importação concluída! {total_novos} novo(s) produto(s) cadastrado(s) e {total_atualizados} produto(s) atualizado(s) no estoque.",
                "sucesso",
            )
        else:
            flash("Nenhum produto foi importado.", "aviso")

        return jsonify({"sucesso": True, "novos": total_novos, "atualizados": total_atualizados})

    except Exception as e:
        db.session.rollback()
        return jsonify({"sucesso": False, "mensagem": f"Erro ao importar XML: {str(e)}"}), 500


# =============================================================================
# ROTAS DE VENDAS
# =============================================================================
# Alias da tela de nova venda.
@app.route("/vendas")
def vendas():
    return redirect(url_for("relatorios", **request.args.to_dict(flat=True)))


# Tela de caixa: monta carrinho, registra venda e baixa estoque.
@app.route("/vendas/nova", methods=["GET", "POST"])
def nova_venda():
    lista_produtos = Produto.query.order_by(Produto.nome).all()

    if request.method == "POST":
        cpf_nota = request.form.get("cpf_nota", "").strip()
        acao = request.form.get("acao", "salvar")
        forma_pagamento = request.form.get("forma_pagamento", "").strip()
        dinheiro_recebido = None
        troco = None
        itens_venda = []
        itens_avulsos = []
        total = 0.0

        if forma_pagamento not in FORMAS_PAGAMENTO:
            flash("Escolha uma forma de pagamento.", "aviso")
            return redirect(url_for("nova_venda"))

        try:
            itens_recebidos = json.loads(request.form.get("itens_json", "[]"))
        except json.JSONDecodeError:
            itens_recebidos = []

        quantidades_por_produto = {}
        for item in itens_recebidos:
            quantidade = ler_quantidade(item.get("quantidade", 0))
            if quantidade <= 0:
                continue

            if item.get("avulso"):
                nome = str(item.get("nome", "")).strip()
                preco = float(item.get("preco", 0) or 0)
                unidade = normalizar_unidade(item.get("unidade", "un"))
                if nome and preco > 0:
                    if unidade == "kg" and "(kg)" not in nome.lower():
                        nome = f"{nome} (kg)"
                    itens_avulsos.append({"nome": nome, "quantidade": quantidade, "preco": preco})
                continue

            produto_id = int(item.get("produto_id", 0) or 0)
            if produto_id:
                quantidades_por_produto[produto_id] = quantidades_por_produto.get(produto_id, 0) + quantidade

        for produto_id, quantidade in quantidades_por_produto.items():
            produto = db.session.get(Produto, produto_id)
            if not produto:
                continue

            if quantidade > produto.quantidade:
                flash(f"Estoque insuficiente para {produto.nome}.", "perigo")
                return redirect(url_for("nova_venda"))

            total += produto.preco * quantidade
            itens_venda.append((produto, quantidade, produto.preco))

        for item in itens_avulsos:
            total += item["preco"] * item["quantidade"]

        if not itens_venda and not itens_avulsos:
            flash("Leia o código de pelo menos um item ou adicione manualmente.", "aviso")
            return redirect(url_for("nova_venda"))

        if forma_pagamento == "Dinheiro":
            dinheiro_recebido = ler_float(request.form.get("dinheiro_recebido", "0"))
            if dinheiro_recebido < total:
                flash("Valor recebido em dinheiro menor que o total da compra.", "aviso")
                return redirect(url_for("nova_venda"))
            troco = round(dinheiro_recebido - total, 2)

        venda = Venda(
            total=total,
            cpf_nota=cpf_nota,
            forma_pagamento=forma_pagamento,
            dinheiro_recebido=dinheiro_recebido,
            troco=troco,
        )
        db.session.add(venda)
        db.session.flush()

        for produto, quantidade, preco_unitario in itens_venda:
            produto.quantidade -= quantidade
            db.session.add(ItemVenda(
                venda_id=venda.id,
                produto_id=produto.id,
                quantidade=quantidade,
                preco_unitario=preco_unitario,
            ))

        for item in itens_avulsos:
            db.session.add(ItemVenda(
                venda_id=venda.id,
                produto_id=None,
                nome_avulso=item["nome"],
                quantidade=item["quantidade"],
                preco_unitario=item["preco"],
            ))

        db.session.commit()
        flash("Venda registrada.", "sucesso")
        
        # =====================================================================
        # ENCAIXANDO A LOGICA DA IMPRESSORA DARUMA DR800 
        # =====================================================================
        try:
    # Lembre-se de verificar se sua impressora está na COM3 no Windows
            with serial.Serial('COM3', 115200, timeout=2) as porta_impressora:
        
                # =============================================================
                # COMANDOS DE CONFIGURAÇÃO (DARUMA)
                # =============================================================
                # Ativa Fonte B (letra menor) + Modo Condensado (letra mais estreita)
                config_fonte_pequena = "\x1b\x4d\x01" + "\x0f"
                
                # Começamos o cupom aplicando a configuração de letra reduzida
                corpo_cupom = config_fonte_pequena
                
                # Agora continua o texto normal do seu cupom:
                corpo_cupom += "MERCADO MODELO LTDA\n"
                corpo_cupom += "RAZAO SOCIAL AQUI\n"
                corpo_cupom += "CNPJ: 00.000.000/0001-00\n"
                corpo_cupom += "-" * 56 + "\n"
                corpo_cupom += f"Data: {venda.criada_em.strftime('%d/%m/%Y %H:%M')}\n"
                corpo_cupom += f"Cupom No: {venda.id}\n"
                corpo_cupom += "-" * 56 + "\n" # Aumentado para 56 devido ao modo condensado
                corpo_cupom += "Qtd  | Produto                | Preco Un. | Total\n"
                corpo_cupom += "-" * 56 + "\n"
                
                # Listando os itens que foram vendidos
                for item in venda.itens:
                    nome_prod = item.produto.nome if item.produto else item.nome_avulso
                    total_item = item.quantidade * item.preco_unitario
                    corpo_cupom += f"{formatar_quantidade(item.quantidade)}x {nome_prod[:24].ljust(24)} - R$ {total_item:.2f}\n"
                
                # Rodapé com o total da venda
                corpo_cupom += "-" * 56 + "\n"
                corpo_cupom += f"FORMA PAGTO: {venda.forma_pagamento}\n"
                if venda.forma_pagamento == "Dinheiro" and venda.dinheiro_recebido is not None:
                    corpo_cupom += f"DINHEIRO: {formatar_moeda(venda.dinheiro_recebido)}\n"
                    corpo_cupom += f"COMPRA: {formatar_moeda(venda.total)}\n"
                    corpo_cupom += f"TROCO: {formatar_moeda(venda.troco)}\n"
                else:
                    corpo_cupom += f"TOTAL: {formatar_moeda(venda.total)}\n"
                corpo_cupom += f"Sem valor fiscal\n"
                if venda.cpf_nota:
                    corpo_cupom += f"CPF na Nota: {venda.cpf_nota}\n"
                corpo_cupom += "-" * 56 + "\n"
                
                # Mensagem final e espaçamento de ~2cm antes do corte
                corpo_cupom += "Obrigado pela preferencia!\n"
                corpo_cupom += "\n" * 8  # Linhas em branco para dar o espaço de 2 cm
                
                # Comando que avança o papel e ativa a guilhotina (corte) da Daruma
                comando_corte = "\x1bd\x04\x1bm"
                corpo_cupom += comando_corte
                
                # Envia o texto codificado para a impressora
                porta_impressora.write(corpo_cupom.encode('cp1252'))
                
        except Exception as erro_impressora:
            # Se a impressora estiver desligada, exibe o erro no terminal, mas não trava a venda
            print(f"Erro ao tentar imprimir na Daruma: {erro_impressora}")
        # =====================================================================

        produtos_alerta = [produto.nome for produto, _, _ in itens_venda if produto.quantidade <= produto.estoque_minimo]
        if produtos_alerta:
            flash(f"Alerta de estoque mínimo: {', '.join(produtos_alerta)}.", "perigo")
        if acao == "imprimir":
            return redirect(url_for("nova_venda", imprimir=venda.id))
        return redirect(url_for("nova_venda"))

    return render_template(
        "formulario_venda.html",
        produtos=lista_produtos,
        produtos_json=[produto_para_json(produto) for produto in lista_produtos],
        formas_pagamento=FORMAS_PAGAMENTO,
        venda_para_imprimir=request.args.get("imprimir", type=int),
    )


# Cancela uma venda e devolve ao estoque os itens que eram produtos cadastrados.
@app.route("/venda/<int:venda_id>/cancelar", methods=["POST"])
def cancelar_venda(venda_id):
    venda = Venda.query.get_or_404(venda_id)

    for item in venda.itens:
        if item.produto:
            item.produto.quantidade += item.quantidade

    db.session.delete(venda)
    db.session.commit()
    flash("Venda cancelada e estoque devolvido.", "sucesso")
    proximo = request.form.get("proximo") or url_for("relatorios")
    if not proximo.startswith("/"):
        proximo = url_for("relatorios")
    return redirect(proximo)


# Edita uma venda antiga e recalcula estoque/total.
@app.route("/venda/<int:venda_id>/editar", methods=["GET", "POST"])
def editar_venda(venda_id):
    venda = Venda.query.get_or_404(venda_id)
    lista_produtos = Produto.query.order_by(Produto.nome).all()

    if request.method == "POST":
        itens_novos = []
        quantidades_atuais = {}
        quantidades_novas = {}
        total = 0.0
        forma_pagamento = request.form.get("forma_pagamento", venda.forma_pagamento or "Não informado").strip()

        if forma_pagamento not in FORMAS_PAGAMENTO and forma_pagamento != "Não informado":
            flash("Forma de pagamento inválida.", "aviso")
            return redirect(url_for("editar_venda", venda_id=venda.id))

        for item in venda.itens:
            if item.produto_id:
                quantidades_atuais[item.produto_id] = quantidades_atuais.get(item.produto_id, 0) + item.quantidade

        total_linhas = ler_inteiro(request.form.get("total_linhas", "0"))
        for indice in range(total_linhas):
            if request.form.get(f"item_{indice}_remover") == "on":
                continue

            tipo = request.form.get(f"item_{indice}_tipo", "")
            quantidade = ler_inteiro(request.form.get(f"item_{indice}_quantidade", "0"))
            preco = ler_float(request.form.get(f"item_{indice}_preco", "0"))
            if quantidade <= 0 or preco < 0:
                flash("Quantidade precisa ser maior que zero e preço não pode ser negativo.", "aviso")
                return redirect(url_for("editar_venda", venda_id=venda.id))

            if tipo == "produto":
                produto_id = ler_inteiro(request.form.get(f"item_{indice}_produto_id", "0"))
                produto = db.session.get(Produto, produto_id)
                if not produto:
                    continue
                itens_novos.append({"produto": produto, "nome_avulso": None, "quantidade": quantidade, "preco": preco})
                quantidades_novas[produto.id] = quantidades_novas.get(produto.id, 0) + quantidade
                total += quantidade * preco
            else:
                nome = request.form.get(f"item_{indice}_nome", "").strip()
                if not nome:
                    flash("Informe o nome do item avulso.", "aviso")
                    return redirect(url_for("editar_venda", venda_id=venda.id))
                itens_novos.append({"produto": None, "nome_avulso": nome, "quantidade": quantidade, "preco": preco})
                total += quantidade * preco

        novo_produto_id = ler_inteiro(request.form.get("novo_produto_id", "0"))
        novo_produto_qtd = ler_inteiro(request.form.get("novo_produto_quantidade", "0"))
        if novo_produto_id and novo_produto_qtd > 0:
            produto = db.session.get(Produto, novo_produto_id)
            if produto:
                preco_texto = request.form.get("novo_produto_preco", "").strip()
                preco = ler_float(preco_texto) if preco_texto else produto.preco
                itens_novos.append({"produto": produto, "nome_avulso": None, "quantidade": novo_produto_qtd, "preco": preco})
                quantidades_novas[produto.id] = quantidades_novas.get(produto.id, 0) + novo_produto_qtd
                total += novo_produto_qtd * preco

        novo_avulso_nome = request.form.get("novo_avulso_nome", "").strip()
        novo_avulso_qtd = ler_inteiro(request.form.get("novo_avulso_quantidade", "0"))
        novo_avulso_preco = ler_float(request.form.get("novo_avulso_preco", "0"))
        if novo_avulso_nome and novo_avulso_qtd > 0 and novo_avulso_preco > 0:
            itens_novos.append({
                "produto": None,
                "nome_avulso": novo_avulso_nome,
                "quantidade": novo_avulso_qtd,
                "preco": novo_avulso_preco,
            })
            total += novo_avulso_qtd * novo_avulso_preco

        if not itens_novos:
            flash("A compra precisa ter pelo menos um item.", "aviso")
            return redirect(url_for("editar_venda", venda_id=venda.id))

        for produto_id, quantidade_nova in quantidades_novas.items():
            produto = db.session.get(Produto, produto_id)
            disponivel = produto.quantidade + quantidades_atuais.get(produto_id, 0)
            if quantidade_nova > disponivel:
                flash(f"Estoque insuficiente para {produto.nome}. Disponível: {disponivel}.", "perigo")
                return redirect(url_for("editar_venda", venda_id=venda.id))

        data_texto = request.form.get("criada_em", "").strip()
        if data_texto:
            try:
                venda.criada_em = datetime.strptime(data_texto, "%Y-%m-%dT%H:%M")
            except ValueError:
                flash("Data da venda inválida.", "aviso")
                return redirect(url_for("editar_venda", venda_id=venda.id))

        venda.cpf_nota = request.form.get("cpf_nota", "").strip()
        venda.forma_pagamento = forma_pagamento
        venda.total = total
        if forma_pagamento != "Dinheiro":
            venda.dinheiro_recebido = None
            venda.troco = None
        elif venda.dinheiro_recebido is not None:
            venda.troco = round(venda.dinheiro_recebido - total, 2)

        for item in venda.itens:
            if item.produto:
                item.produto.quantidade += item.quantidade
            db.session.delete(item)
        db.session.flush()

        for item in itens_novos:
            produto = item["produto"]
            if produto:
                produto.quantidade -= item["quantidade"]
            db.session.add(ItemVenda(
                venda_id=venda.id,
                produto_id=produto.id if produto else None,
                nome_avulso=item["nome_avulso"],
                quantidade=item["quantidade"],
                preco_unitario=item["preco"],
            ))

        db.session.commit()
        flash("Compra atualizada.", "sucesso")
        return redirect(url_for("relatorios"))

    return render_template(
        "formulario_historico.html",
        venda=venda,
        produtos=lista_produtos,
        formas_pagamento=FORMAS_PAGAMENTO,
        nome_item_venda=nome_item_venda,
    )


# Renderiza o cupom de uma venda especifica.
@app.route("/venda/<int:venda_id>/cupom")
def cupom_venda(venda_id):
    venda = Venda.query.get_or_404(venda_id)
    return render_template("cupom.html", venda=venda)


# =============================================================================
# ROTAS DE RELATORIOS
# =============================================================================
# Mostra totais, historico de vendas, estoque baixo e entradas de estoque.
@app.route("/relatorios")
def relatorios():
    hoje = datetime.utcnow().date()
    inicio_mes = hoje.replace(day=1)

    faturamento_dia = db.session.query(db.func.sum(Venda.total)).filter(db.func.date(Venda.criada_em) == hoje).scalar() or 0.0
    faturamento_mes = db.session.query(db.func.sum(Venda.total)).filter(db.func.date(Venda.criada_em) >= inicio_mes).scalar() or 0.0
    lista_vendas, filtros = vendas_filtradas()
    produtos_estoque_baixo, filtros_estoque = produtos_alerta_filtrados()
    entradas, filtros_entradas = entradas_filtradas()

    return render_template(
        "relatorios.html",
        faturamento_dia=faturamento_dia,
        faturamento_mes=faturamento_mes,
        hoje=hoje,
        vendas=lista_vendas,
        filtros=filtros,
        filtros_estoque=filtros_estoque,
        filtros_entradas=filtros_entradas,
        formas_pagamento=FORMAS_PAGAMENTO,
        entradas=entradas,
        categorias=categorias_cadastradas(),
        produtos_estoque_baixo=produtos_estoque_baixo,
        texto_itens=texto_itens,
    )


# Exporta todas as vendas em CSV.
@app.route("/relatorios/csv")
def relatorios_csv():
    vendas_exportar = Venda.query.order_by(Venda.criada_em.desc()).all()

    texto_csv = StringIO()
    escritor = csv.writer(texto_csv, delimiter=";", quotechar='"', quoting=csv.QUOTE_MINIMAL)
    escritor.writerow(["ID", "Data", "CPF", "Pagamento", "Itens", "Total"])

    for venda in vendas_exportar:
        escritor.writerow([
            venda.id,
            venda.criada_em.strftime("%d/%m/%Y %H:%M:%S"),
            venda.cpf_nota or "",
            venda.forma_pagamento or "",
            texto_itens(venda),
            f"{venda.total:.2f}".replace(".", ","),
        ])

    arquivo = BytesIO(texto_csv.getvalue().encode("utf-8-sig"))
    arquivo.seek(0)
    return send_file(
        arquivo,
        mimetype="text/csv; charset=utf-8",
        as_attachment=True,
        download_name="relatorio_vendas.csv",
    )


# =============================================================================
# INICIALIZACAO DO SERVIDOR
# =============================================================================
# Prepara o banco, abre o navegador e sobe o Flask somente no proprio computador.
def iniciar_servidor():
    with app.app_context():
        preparar_banco()
        app.config["BANCO_PREPARADO"] = True
    threading.Timer(1.0, lambda: webbrowser.open("http://127.0.0.1:5000")).start()
    app.run(host="127.0.0.1", port=5000, debug=False, use_reloader=False)


# Executa o servidor quando o arquivo e aberto diretamente pelo Python.
if __name__ == "__main__":
    iniciar_servidor()


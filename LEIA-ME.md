# Sistema Mercado Modelo

Sistema simples para uma mercearia pequena. Ele controla produtos, estoque, vendas e relatórios básicos.

## Telas

- Estoque: cadastro, edição, exclusão e entrada de produtos por código de barras.
- Cada produto tem código de barras, estoque mínimo, categoria e marcação de perecível.
- Caixa: lê códigos de barras, soma itens repetidos, escolhe forma de pagamento e baixa produtos do estoque.
- Relatórios: mostra estoque mínimo, histórico filtrável de vendas, entradas de estoque e exporta CSV de vendas.

## Como executar

O sistema precisa ser aberto pelo Flask. Se abrir um arquivo da pasta `paginas`
direto no navegador, os codigos `{% ... %}` e `{{ ... }}` vao aparecer na tela.

No Windows, o jeito mais simples e dar dois cliques em:

```text
INICIAR_SISTEMA.bat
```

<<<<<<< HEAD
Ele apenas inicia o servidor local e abre o navegador no endereco correto.
Ele nao baixa nem atualiza dependencias.

## Como instalar ou atualizar dependencias

Use este arquivo somente quando for preparar o computador pela primeira vez ou
quando `dependencias.txt` mudar:

```text
ATUALIZAR_DEPENDENCIAS.bat
```

Depois que ele terminar, abra o sistema normalmente pelo `INICIAR_SISTEMA.bat`.
=======
Ele inicia o servidor local e abre o navegador no endereco correto.
>>>>>>> d1e88482ae9b99139c7c92b99215a765b095ce41

Tambem pode executar manualmente:

```bash
pip install -r dependencias.txt
python aplicativo.py
```

Depois acesse:

```text
http://127.0.0.1:5000
```


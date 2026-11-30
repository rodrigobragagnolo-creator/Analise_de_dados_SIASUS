#!/usr/bin/env python3
"""Importa CSV ou DBF grande para SQLite, sem carregar tudo na memória.

Exemplos (PowerShell / Terminal):
  python importar_para_sqlite.py "C:\\Dados\\PARS2608.csv" --banco "C:\\Dados\\pars.sqlite" --tabela pars
  python importar_para_sqlite.py "C:\\Dados\\PARS2608.csv" --banco "C:\\Dados\\pars.sqlite" --separador ";"
  python importar_para_sqlite.py "C:\\Dados\\PARS2608.dbf" --banco "C:\\Dados\\pars.sqlite" --tabela pars

Para DBF, instale: python -m pip install dbfread

ATENCAO: a tabela de destino, se existir, sera SUBSTITUIDA.
Todos os campos sao importados como TEXT para preservar o conteudo original.
"""

import argparse
import csv
import sqlite3
import sys
import time
from pathlib import Path


def identificador(nome: str) -> str:
    """Aspas duplas para identificadores SQL (colunas/tabelas)."""
    return '"' + nome.replace('"', '""') + '"'


def nomes_unicos(nomes):
    usados = set()
    saida = []
    for indice, original in enumerate(nomes, 1):
        base = str(original).lstrip('\ufeff').strip() or f"campo_{indice}"
        atual = base
        sufixo = 2
        while atual.casefold() in usados:
            atual = f"{base}_{sufixo}"
            sufixo += 1
        usados.add(atual.casefold())
        saida.append(atual)
    return saida


def detectar_codificacao(caminho: Path) -> str:
    with caminho.open("rb") as f:
        amostra = f.read(1024 * 1024)
    # Evitar interpretar um caractere UTF-8 cortado no fim da amostra.
    if b"\n" in amostra:
        amostra = amostra[:amostra.rfind(b"\n") + 1]
    for codificacao in ("utf-8-sig", "cp1252", "latin1"):
        try:
            amostra.decode(codificacao)
            return codificacao
        except UnicodeDecodeError:
            pass
    return "latin1"


def detectar_separador(amostra: str) -> str:
    candidatos = ",;\t|"
    try:
        separador = csv.Sniffer().sniff(amostra, delimiters=candidatos).delimiter
        if separador in candidatos:
            return separador
    except csv.Error:
        pass
    primeira = amostra.splitlines()[0] if amostra.splitlines() else ""
    return max(candidatos, key=primeira.count)


def converter_valor(valor):
    if valor is None:
        return None
    if isinstance(valor, bytes):
        return valor.hex()  # Campos binarios, se existirem, em representacao hexadecimal.
    if hasattr(valor, "isoformat"):
        return valor.isoformat()  # Datas/horas do DBF.
    return str(valor)


def abrir_entrada(arquivo: Path, codificacao: str, separador: str | None):
    """Retorna nomes de colunas, iterador de registros e recurso a fechar."""
    if arquivo.suffix.lower() == ".csv":
        if codificacao == "auto":
            codificacao = detectar_codificacao(arquivo)
        f = arquivo.open("r", encoding=codificacao, errors="strict", newline="", buffering=1024 * 1024)
        try:
            trecho = f.read(32768)
            f.seek(0)
            sep = separador if separador is not None else detectar_separador(trecho)
            leitor = csv.reader(f, delimiter=sep, quotechar='"')
            cabecalho = next(leitor)
            if len(cabecalho) < 2:
                raise ValueError("O cabeçalho foi interpretado com menos de duas colunas. Confira --separador.")
            print(f"CSV: codificação={codificacao}; separador={sep!r}; colunas={len(cabecalho)}", flush=True)
            return cabecalho, ((leitor.line_num, linha) for linha in leitor), f
        except Exception:
            f.close()
            raise

    if arquivo.suffix.lower() == ".dbf":
        try:
            from dbfread import DBF
        except ImportError as exc:
            raise RuntimeError("Para ler DBF, execute: python -m pip install dbfread") from exc
        opcoes = {"load": False, "char_decode_errors": "strict"}
        if codificacao != "auto":
            opcoes["encoding"] = codificacao
        tabela = DBF(str(arquivo), **opcoes)
        cabecalho = tabela.field_names
        print(f"DBF: {len(cabecalho)} campos; codificação={tabela.encoding}", flush=True)
        return cabecalho, ((i, [converter_valor(r.get(c)) for c in cabecalho])
                           for i, r in enumerate(tabela, 1)), None

    raise ValueError("Formato não suportado: use .csv ou .dbf")


def importar(args):
    arquivo = Path(args.arquivo).expanduser().resolve()
    if not arquivo.is_file():
        raise FileNotFoundError(f"Arquivo não encontrado: {arquivo}")

    banco = Path(args.banco).expanduser().resolve()
    banco.parent.mkdir(parents=True, exist_ok=True)
    if banco == arquivo:
        raise ValueError("O banco de destino não pode ser o mesmo arquivo de entrada.")

    inicio = time.perf_counter()
    colunas_originais, registros, recurso = abrir_entrada(arquivo, args.encoding, args.separador)
    colunas = nomes_unicos(colunas_originais)

    # Registrar linhas inválidas de CSV sem precisar interromper a importação.
    arquivo_rejeitados = banco.with_name(f"{banco.stem}_linhas_invalidas.csv")
    falhas = 0
    linhas = 0
    lote = []
    conn = None
    log = None
    try:
        conn = sqlite3.connect(str(banco))
        # Ajustes para criação de um banco NOVO a partir de fontes preservadas.
        # Mais rápido, mas uma queda de energia pode exigir refazer a importação.
        conn.execute("PRAGMA journal_mode=OFF")
        conn.execute("PRAGMA synchronous=OFF")
        conn.execute("PRAGMA cache_size=-65536")  # Até cerca de 64 MiB para o cache do SQLite.
        conn.execute("PRAGMA temp_store=MEMORY")

        tabela_sql = identificador(args.tabela)
        conn.execute(f"DROP TABLE IF EXISTS {tabela_sql}")
        campos_sql = ", ".join(f"{identificador(c)} TEXT" for c in colunas)
        conn.execute(f"CREATE TABLE {tabela_sql} ({campos_sql})")
        marcadores = ", ".join("?" for _ in colunas)
        sql_insert = f"INSERT INTO {tabela_sql} VALUES ({marcadores})"

        if arquivo.suffix.lower() == ".csv":
            log = arquivo_rejeitados.open("w", encoding="utf-8", newline="")
            log_writer = csv.writer(log)
            log_writer.writerow(["linha_fisica_final", "colunas_encontradas", "colunas_esperadas", "conteudo"])
        else:
            log_writer = None

        conn.commit()
        conn.execute("BEGIN")
        for linha_origem, valores in registros:
            if len(valores) != len(colunas):
                falhas += 1
                if log_writer:
                    # Conteúdo original completo (com colunas extras ou ausentes).
                    log_writer.writerow([linha_origem, len(valores), len(colunas), repr(valores)])
                continue

            lote.append(valores)
            if len(lote) >= args.lote:
                conn.executemany(sql_insert, lote)
                linhas += len(lote)
                lote.clear()
                if linhas % 100000 < args.lote:
                    print(f"{linhas:,} registros inseridos...".replace(",", "."), flush=True)

        if lote:
            conn.executemany(sql_insert, lote)
            linhas += len(lote)
        conn.commit()
        segundos = time.perf_counter() - inicio
        print(f"\nCONCLUÍDO: {linhas:,} registros; {len(colunas)} colunas; {segundos:.1f} segundos".replace(",", "."))
        print(f"Banco criado: {banco}")
        if arquivo.suffix.lower() == ".csv":
            print(f"Linhas com quantidade diferente de campos: {falhas:,}".replace(",", "."))
            print(f"Relatório de linhas inválidas: {arquivo_rejeitados}")
        print(f"Consulta de teste: SELECT COUNT(*) FROM {tabela_sql};")
        if falhas:
            print("ATENÇÃO: há linhas rejeitadas. Confira o relatório antes de usar os dados.")
    finally:
        if log is not None:
            log.close()
        if recurso is not None:
            recurso.close()
        if conn is not None:
            conn.close()


def main():
    parser = argparse.ArgumentParser(description="Importa CSV ou DBF grande para SQLite, em lotes.")
    parser.add_argument("arquivo", help="Arquivo de entrada .csv ou .dbf")
    parser.add_argument("--banco", default="dados.sqlite", help="Banco SQLite de saída (padrão: dados.sqlite)")
    parser.add_argument("--tabela", default="pars", help="Tabela de saída (padrão: pars)")
    parser.add_argument("--encoding", default="auto", help="Codificação (auto, utf-8-sig, cp1252, latin1, cp850...)")
    parser.add_argument("--separador", default=None, help="Separador do CSV: vírgula, ponto e vírgula ou tab")
    parser.add_argument("--lote", type=int, default=5000, help="Registros por lote (padrão: 5000)")
    args = parser.parse_args()
    if args.lote < 1:
        parser.error("--lote deve ser >= 1")
    if args.separador is not None and len(args.separador) != 1:
        parser.error("--separador deve ter apenas um caractere")
    try:
        importar(args)
    except Exception as erro:
        print(f"\nERRO: {erro}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()

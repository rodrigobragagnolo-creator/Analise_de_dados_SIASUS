#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Importa uma tabela de SQLite para uma tabela MySQL existente em lotes.

Exemplos (Windows):
    py -m pip install mysql-connector-python
    py sqlite_para_mysql_existente.py "C:\\Dados\\pars.sqlite" --banco dbsia2 --tabela pars --verificar
    py sqlite_para_mysql_existente.py "C:\\Dados\\pars.sqlite" --banco dbsia2 --tabela pars

Se dbsia2.pars JA TEM registros, para nao duplicar nem alterar a tabela original:
    py sqlite_para_mysql_existente.py "C:\\Dados\\pars.sqlite" --banco dbsia2 --tabela pars_importada --modelo pars

Para acrescentar deliberadamente a uma tabela nao vazia (RISCO DE DUPLICADOS):
    py sqlite_para_mysql_existente.py "C:\\Dados\\pars.sqlite" --banco dbsia2 --tabela pars --anexar

Nunca executa DROP, TRUNCATE ou DELETE. A origem SQLite e aberta apenas para leitura.
As insercoes confirmadas em lotes anteriores permanecem se houver erro posterior.
"""

import argparse
from getpass import getpass
from pathlib import Path
import sqlite3
import sys
import time


def sql_ident(nome, aspas):
    if not nome or '\x00' in nome:
        raise ValueError(f'Identificador SQL invalido: {nome!r}')
    return aspas + nome.replace(aspas, aspas * 2) + aspas


def my_ident(nome):
    return sql_ident(nome, '`')


def sq_ident(nome):
    return sql_ident(nome, '"')


def nomes_diferentes(origem, destino):
    src = {x.casefold(): x for x in origem}
    dst = {x.casefold(): x for x in destino}
    return [src[x] for x in src.keys() - dst.keys()], [dst[x] for x in dst.keys() - src.keys()]


def executar(args):
    caminho = Path(args.sqlite).expanduser().resolve()
    if not caminho.is_file():
        raise FileNotFoundError(f'Arquivo SQLite nao encontrado: {caminho}')
    if not (1 <= args.lote <= 5000):
        raise ValueError('--lote deve estar entre 1 e 5000')

    try:
        import mysql.connector
    except ImportError as exc:
        raise RuntimeError('Instale a biblioteca: py -m pip install mysql-connector-python') from exc

    inicio = time.perf_counter()
    src_conn = sqlite3.connect(caminho.as_uri() + '?mode=ro', uri=True)
    dst_conn = None
    total = 0
    try:
        src_info = src_conn.execute(f'PRAGMA table_info({sq_ident(args.origem)})').fetchall()
        if not src_info:
            raise RuntimeError(f'Tabela {args.origem!r} nao encontrada no SQLite.')
        colunas_src = [c[1] for c in src_info]
        if len({x.casefold() for x in colunas_src}) != len(colunas_src):
            raise RuntimeError('A origem tem nomes de colunas repetidos (ignorando maiusculas).')

        print(f'Origem: {caminho}  [tabela {args.origem}; {len(colunas_src)} colunas]')
        print(f'Destino: {args.host}:{args.porta} -> {args.banco}.{args.tabela}')
        senha = getpass(f'Senha do MySQL ({args.usuario}): ')
        dst_conn = mysql.connector.connect(
            host=args.host,
            port=args.porta,
            user=args.usuario,
            password=senha,
            database=args.banco,
            autocommit=False,
            connection_timeout=30,
            charset='utf8mb4',
            use_unicode=True,
        )
        cur = dst_conn.cursor()

        def existe_tabela(nome):
            cur.execute(
                'SELECT 1 FROM information_schema.TABLES '
                'WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s LIMIT 1',
                (args.banco, nome),
            )
            return cur.fetchone() is not None

        tabela_existe = existe_tabela(args.tabela)
        if not tabela_existe:
            if args.verificar:
                raise RuntimeError(
                    f'A tabela {args.banco}.{args.tabela} nao existe. '
                    f'Para cria-la copiando a estrutura da tabela pars, use --modelo pars sem --verificar.'
                )
            if not args.modelo:
                raise RuntimeError(
                    f'A tabela {args.banco}.{args.tabela} nao existe. '
                    'Use --modelo pars para criar uma nova tabela com a mesma estrutura.'
                )
            if not existe_tabela(args.modelo):
                raise RuntimeError(f'Tabela modelo {args.banco}.{args.modelo} nao existe.')
            cur.execute(
                f'CREATE TABLE {my_ident(args.banco)}.{my_ident(args.tabela)} '
                f'LIKE {my_ident(args.banco)}.{my_ident(args.modelo)}'
            )
            dst_conn.commit()
            print(f'Criada a tabela {args.banco}.{args.tabela} com a mesma estrutura de {args.modelo}.')

        cur.execute(
            'SELECT COLUMN_NAME FROM information_schema.COLUMNS '
            'WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s ORDER BY ORDINAL_POSITION',
            (args.banco, args.tabela),
        )
        colunas_dst = [c[0] for c in cur.fetchall()]
        if not colunas_dst:
            raise RuntimeError('A tabela MySQL nao possui colunas acessiveis.')
        so_sqlite, so_mysql = nomes_diferentes(colunas_src, colunas_dst)
        if so_sqlite or so_mysql:
            raise RuntimeError(
                'As colunas do SQLite nao correspondem as colunas do MySQL.\n'
                f'Somente no SQLite: {so_sqlite}\n'
                f'Somente no MySQL: {so_mysql}\n'
                'A importacao foi interrompida antes de inserir dados.'
            )

        # Ordem do MySQL. SELECT nomeia explicitamente as colunas do SQLite,
        # para nao depender da ordem original de cada tabela.
        src_por_nome = {x.casefold(): x for x in colunas_src}
        cols_src_order = [src_por_nome[x.casefold()] for x in colunas_dst]
        qtable = f'{my_ident(args.banco)}.{my_ident(args.tabela)}'
        cur.execute(f'SELECT 1 FROM {qtable} LIMIT 1')
        ja_tem_dados = cur.fetchone() is not None
        print(f'Colunas compativeis: {len(colunas_dst)}.')
        print('Tabela de destino:', 'JA CONTEM REGISTROS' if ja_tem_dados else 'vazia')

        if args.verificar:
            print('VERIFICACAO CONCLUIDA. Nenhum registro foi inserido.')
            return

        if ja_tem_dados and not args.anexar:
            raise RuntimeError(
                'A tabela MySQL JA CONTEM registros: para evitar duplicacao, a importacao foi bloqueada.\n'
                'Alternativa segura: execute com --tabela pars_importada --modelo pars\n'
                'Se deseja mesmo acrescentar registros na tabela atual, informe --anexar explicitamente.'
            )
        if args.anexar and ja_tem_dados:
            print('ATENCAO: --anexar selecionado. Registros duplicados podem ser criados.')

        # Ativa o modo estrito para evitar truncamentos silenciosos de CHAR/VARCHAR.
        cur.execute('SELECT @@SESSION.sql_mode')
        modes = (cur.fetchone()[0] or '').upper().split(',')
        if 'STRICT_TRANS_TABLES' not in modes and 'STRICT_ALL_TABLES' not in modes:
            cur.execute("SET SESSION sql_mode = CONCAT_WS(',', @@SESSION.sql_mode, 'STRICT_ALL_TABLES')")

        origem_colunas = ', '.join(sq_ident(x) for x in cols_src_order)
        consulta_origem = (
            f'SELECT {origem_colunas} FROM {sq_ident(args.origem)}'
        )
        sql_insert = (
            f'INSERT INTO {qtable} '
            f'({", ".join(my_ident(x) for x in colunas_dst)}) '
            f'VALUES ({", ".join(["%s"] * len(colunas_dst))})'
        )
        cursor_origem = src_conn.execute(consulta_origem)
        print(f'Importando lotes de {args.lote} registros...')
        while True:
            lote = cursor_origem.fetchmany(args.lote)
            if not lote:
                break
            try:
                cur.executemany(sql_insert, lote)
                dst_conn.commit()
            except Exception:
                dst_conn.rollback()
                print(f'Falha no lote iniciado apos {total:,} registros confirmados.', file=sys.stderr)
                raise
            total += len(lote)
            if total % 100000 < len(lote):
                print(f'Enviados: {total:,} registros; tempo: {time.perf_counter() - inicio:.0f}s', flush=True)

        print(f'CONCLUIDO! {total:,} registros enviados em {time.perf_counter() - inicio:.0f}s.')
        print(f'Consulte no MySQL: SELECT COUNT(*) FROM {qtable};')
    except Exception:
        if total:
            print(f'ATENCAO: {total:,} registros de lotes anteriores ja foram confirmados no MySQL.', file=sys.stderr)
        raise
    finally:
        src_conn.close()
        if dst_conn is not None:
            dst_conn.close()


def main():
    p = argparse.ArgumentParser(
        description='Transfere dados do SQLite para uma tabela MySQL existente, em lotes.'
    )
    p.add_argument('sqlite', help='Caminho do arquivo .sqlite ou .db')
    p.add_argument('--origem', default='pars', help='Tabela do SQLite (padrao: pars)')
    p.add_argument('--banco', default='dbsia2', help='Banco/schema MySQL (padrao: dbsia2)')
    p.add_argument('--tabela', default='pars', help='Tabela MySQL (padrao: pars)')
    p.add_argument('--modelo', help='Se --tabela nao existir, cria com a estrutura desta tabela')
    p.add_argument('--host', default='127.0.0.1')
    p.add_argument('--porta', type=int, default=3306)
    p.add_argument('--usuario', default='root')
    p.add_argument('--lote', type=int, default=500)
    p.add_argument('--verificar', action='store_true', help='Somente confere conexao, colunas e se destino tem dados')
    p.add_argument('--anexar', action='store_true', help='Permite inserir em tabela nao vazia; pode duplicar dados')
    args = p.parse_args()
    try:
        executar(args)
    except (ValueError, FileNotFoundError, sqlite3.Error, RuntimeError, Exception) as erro:
        print(f'ERRO: {erro}', file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()

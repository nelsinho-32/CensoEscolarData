import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "CensoEscolarAPI20262" / "censoescolar.db"


def get_connection(db_path=None):
    caminho = Path(db_path) if db_path else DB_PATH
    caminho.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(caminho)


def criar_tabela(conexao):
    conexao.execute("""
        CREATE TABLE IF NOT EXISTS tb_instituicao_ensino (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            no_entidade TEXT NOT NULL,
            co_entidade TEXT NOT NULL UNIQUE,
            no_uf TEXT NOT NULL,
            sg_uf TEXT NOT NULL,
            co_uf INTEGER NOT NULL,
            no_municipio TEXT NOT NULL,
            co_municipio INTEGER NOT NULL,
            nu_ano_censo INTEGER NOT NULL,
            qt_mat_bas INTEGER NOT NULL DEFAULT 0,
            qt_mat_inf INTEGER NOT NULL DEFAULT 0,
            qt_mat_fund INTEGER NOT NULL DEFAULT 0,
            qt_mat_med INTEGER NOT NULL DEFAULT 0,
            qt_mat_prof INTEGER NOT NULL DEFAULT 0,
            qt_mat_eja INTEGER NOT NULL DEFAULT 0,
            qt_mat_esp INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            deleted_at TIMESTAMP NULL
        )
    """)
    conexao.commit()

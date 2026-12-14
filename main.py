import os
from pathlib import Path
import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from database import (
    get_engine,
    get_session,
    criar_tabelas,
    Uf,
    Municipio,
    InstituicaoEnsino,
    CursoTecnico,
    InstituicaoCurso,
)

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent

LOCAIS_DADOS = [
    os.getenv("PASTA_DADOS"),
    BASE_DIR / "microdados_censo_escolar_2025" / "dados",
    BASE_DIR.parent / "CensoEscolarAPI20262" / "microdados_censo_escolar_2025" / "dados",
    BASE_DIR.parent / "microdados_censo_escolar_2025" / "dados",
    BASE_DIR / "dados",
]

PASTA_DADOS = None
for local in LOCAIS_DADOS:
    if local and Path(local).exists():
        PASTA_DADOS = Path(local)
        break

ARQUIVO_ESCOLA = PASTA_DADOS / "Tabela_Escola_2025.csv" if PASTA_DADOS else None
ARQUIVO_MATRICULA = PASTA_DADOS / "Tabela_Matricula_2025.csv" if PASTA_DADOS else None
ARQUIVO_CURSO_TECNICO = PASTA_DADOS / "Tabela_Curso_Tecnico_2025.csv" if PASTA_DADOS else None
ARQUIVO_UF_MUNICIPIO = BASE_DIR.parent / "CensoEscolarAPI20262" / "dataset" / "uf_municipio_ibge.sql"

UFS_PERMITIDAS = [
    "MA", "PI", "CE", "RN", "PB", "PE", "AL", "SE", "BA",
    "MG", "ES", "RJ", "SP"
]

COLUNAS_ESCOLA = [
    "NU_ANO_CENSO",
    "NO_ENTIDADE",
    "CO_ENTIDADE",
    "NO_UF",
    "SG_UF",
    "CO_UF",
    "NO_MUNICIPIO",
    "CO_MUNICIPIO",
    "IN_INTERNET",
    "IN_BIBLIOTECA",
    "IN_LABORATORIO_INFORMATICA",
    "IN_QUADRA_ESPORTES",
    "IN_ACESSIBILIDADE_INEXISTENTE",
    "IN_AGUA_POTAVEL",
    "IN_ESGOTO_INEXISTENTE",
]

COLUNAS_MATRICULA = [
    "CO_ENTIDADE",
    "QT_MAT_BAS",
    "QT_MAT_INF",
    "QT_MAT_FUND",
    "QT_MAT_MED",
    "QT_MAT_PROF",
    "QT_MAT_EJA",
    "QT_MAT_ESP",
]

COLUNAS_CURSO = [
    "NU_ANO_CENSO",
    "CO_ENTIDADE",
    "NO_AREA_CURSO_PROFISSIONAL",
    "ID_AREA_CURSO_PROFISSIONAL",
    "NO_CURSO_EDUC_PROFISSIONAL",
    "CO_CURSO_EDUC_PROFISSIONAL",
    "QT_CURSO_TEC",
    "QT_MAT_CURSO_TEC",
]

CHUNK_SIZE = 10_000


def to_int(valor, default=0):
    return int(valor) if pd.notna(valor) else default


def carregar_matriculas():
    partes = []
    for chunk in pd.read_csv(
        ARQUIVO_MATRICULA,
        sep=";",
        encoding="latin1",
        usecols=COLUNAS_MATRICULA,
        chunksize=CHUNK_SIZE,
        low_memory=False
    ):
        partes.append(chunk)
    df = pd.concat(partes, ignore_index=True)
    return df.drop_duplicates(subset=["CO_ENTIDADE"])


def importar_ufs_municipios(engine, ufs_dict, municipios_dict):
    if ARQUIVO_UF_MUNICIPIO.exists():
        raw_conn = engine.raw_connection()
        try:
            with open(ARQUIVO_UF_MUNICIPIO, encoding="utf-8") as file:
                sql_content = file.read()
            with raw_conn.cursor() as cursor:
                cursor.execute(sql_content)
            raw_conn.commit()
            print("Tabelas tb_uf e tb_municipio carregadas a partir de uf_municipio_ibge.sql.")
            return
        finally:
            raw_conn.close()

    with get_session(engine) as session:
        if ufs_dict:
            stmt_uf = pg_insert(Uf).values(
                [{"co_uf": k, "no_uf": v} for k, v in ufs_dict.items()]
            ).on_conflict_do_nothing(index_elements=["co_uf"])
            session.execute(stmt_uf)

        if municipios_dict:
            stmt_mun = pg_insert(Municipio).values(
                [
                    {"co_municipio": k, "co_uf": v[0], "no_municipio": v[1]}
                    for k, v in municipios_dict.items()
                ]
            ).on_conflict_do_nothing(index_elements=["co_municipio"])
            session.execute(stmt_mun)

        session.commit()


def importar_cursos(engine):
    if not ARQUIVO_CURSO_TECNICO or not ARQUIVO_CURSO_TECNICO.exists():
        print("Arquivo Tabela_Curso_Tecnico_2025.csv não encontrado.")
        return 0

    with get_session(engine) as session:
        rows_ie = session.execute(select(InstituicaoEnsino.co_entidade, InstituicaoEnsino.id)).all()
        mapa_ie = {str(row[0]): row[1] for row in rows_ie}

    if not mapa_ie:
        return 0

    cursos_unicos = {}
    vinculos_brutos = []

    blocos = pd.read_csv(
        ARQUIVO_CURSO_TECNICO,
        sep=";",
        encoding="latin1",
        usecols=COLUNAS_CURSO,
        chunksize=CHUNK_SIZE,
        low_memory=False
    )

    for df in blocos:
        df["CO_ENTIDADE"] = df["CO_ENTIDADE"].astype(str)
        df = df[df["CO_ENTIDADE"].isin(mapa_ie)]
        if df.empty:
            continue

        for row in df.itertuples(index=False):
            co_curso = int(row.CO_CURSO_EDUC_PROFISSIONAL)
            if co_curso not in cursos_unicos:
                cursos_unicos[co_curso] = {
                    "co_curso": co_curso,
                    "nome": str(row.NO_CURSO_EDUC_PROFISSIONAL),
                    "codigo_area": to_int(row.ID_AREA_CURSO_PROFISSIONAL, None),
                    "nome_area": str(row.NO_AREA_CURSO_PROFISSIONAL) if pd.notna(row.NO_AREA_CURSO_PROFISSIONAL) else None,
                }
            vinculos_brutos.append((
                mapa_ie[str(row.CO_ENTIDADE)],
                co_curso,
                int(row.NU_ANO_CENSO),
                to_int(row.QT_CURSO_TEC, 0),
                to_int(row.QT_MAT_CURSO_TEC, 0),
            ))

    with get_session(engine) as session:
        if cursos_unicos:
            stmt_cursos = pg_insert(CursoTecnico).values(
                list(cursos_unicos.values())
            ).on_conflict_do_nothing(index_elements=["co_curso"])
            session.execute(stmt_cursos)
            session.commit()

        rows_curso = session.execute(select(CursoTecnico.co_curso, CursoTecnico.id)).all()
        mapa_curso = {int(row[0]): row[1] for row in rows_curso}

        vinculos = [
            {
                "instituicao_ensino_id": ie_id,
                "curso_id": mapa_curso[co_curso],
                "ano_censo": ano,
                "quantidade_cursos": qt_cursos,
                "quantidade_matriculas": qt_mat,
            }
            for ie_id, co_curso, ano, qt_cursos, qt_mat in vinculos_brutos
            if co_curso in mapa_curso
        ]

        for i in range(0, len(vinculos), 2000):
            lote = vinculos[i:i + 2000]
            stmt_vinculos = pg_insert(InstituicaoCurso).values(lote).on_conflict_do_nothing(
                constraint="uk_instituicao_curso"
            )
            session.execute(stmt_vinculos)
            session.commit()

    print(f"Importação de cursos concluída: {len(cursos_unicos)} cursos, {len(vinculos)} vínculos.")
    return len(vinculos)


def importar_dados():
    if not PASTA_DADOS or not PASTA_DADOS.exists():
        raise FileNotFoundError(f"Pasta de microdados não encontrada: {PASTA_DADOS}")

    if not ARQUIVO_ESCOLA or not ARQUIVO_ESCOLA.exists() or not ARQUIVO_MATRICULA or not ARQUIVO_MATRICULA.exists():
        raise FileNotFoundError(f"Arquivos Tabela_Escola_2025.csv e Tabela_Matricula_2025.csv não encontrados em: {PASTA_DADOS}")

    engine = get_engine()
    criar_tabelas(engine, recriar=True)

    df_matriculas = carregar_matriculas()
    total_importado = 0
    codigos_vistos = set()
    ufs_dict = {}
    municipios_dict = {}

    blocos = pd.read_csv(
        ARQUIVO_ESCOLA,
        sep=";",
        encoding="latin1",
        usecols=COLUNAS_ESCOLA,
        chunksize=CHUNK_SIZE,
        low_memory=False
    )

    with get_session(engine) as session:
        for numero_bloco, chunk in enumerate(blocos, start=1):
            filtrado = chunk[chunk["SG_UF"].isin(UFS_PERMITIDAS)].copy()
            if filtrado.empty:
                continue

            merged = pd.merge(filtrado, df_matriculas, on="CO_ENTIDADE", how="inner")
            if merged.empty:
                continue

            merged = merged.drop_duplicates(subset=["CO_ENTIDADE"])
            merged["CO_ENTIDADE"] = merged["CO_ENTIDADE"].astype(str)
            merged = merged[~merged["CO_ENTIDADE"].isin(codigos_vistos)]
            if merged.empty:
                continue

            codigos_vistos.update(merged["CO_ENTIDADE"].tolist())

            registros = []
            for row in merged.itertuples(index=False):
                co_uf = int(row.CO_UF)
                no_uf = str(row.NO_UF)
                co_mun = int(row.CO_MUNICIPIO)
                no_mun = str(row.NO_MUNICIPIO)
                ufs_dict[co_uf] = no_uf
                municipios_dict[co_mun] = (co_uf, no_mun)

                registros.append({
                    "no_entidade": str(row.NO_ENTIDADE),
                    "co_entidade": str(row.CO_ENTIDADE),
                    "no_uf": no_uf,
                    "sg_uf": str(row.SG_UF),
                    "co_uf": co_uf,
                    "no_municipio": no_mun,
                    "co_municipio": co_mun,
                    "nu_ano_censo": int(row.NU_ANO_CENSO),
                    "qt_mat_bas": to_int(row.QT_MAT_BAS),
                    "qt_mat_inf": to_int(row.QT_MAT_INF),
                    "qt_mat_fund": to_int(row.QT_MAT_FUND),
                    "qt_mat_med": to_int(row.QT_MAT_MED),
                    "qt_mat_prof": to_int(row.QT_MAT_PROF),
                    "qt_mat_eja": to_int(row.QT_MAT_EJA),
                    "qt_mat_esp": to_int(row.QT_MAT_ESP),
                    "in_internet": to_int(row.IN_INTERNET, None),
                    "in_biblioteca": to_int(row.IN_BIBLIOTECA, None),
                    "in_laboratorio_informatica": to_int(row.IN_LABORATORIO_INFORMATICA, None),
                    "in_quadra_esportes": to_int(row.IN_QUADRA_ESPORTES, None),
                    "in_acessibilidade_inexistente": to_int(row.IN_ACESSIBILIDADE_INEXISTENTE, None),
                    "in_agua_potavel": to_int(row.IN_AGUA_POTAVEL, None),
                    "in_esgoto_inexistente": to_int(row.IN_ESGOTO_INEXISTENTE, None),
                })

            for i in range(0, len(registros), 2000):
                lote = registros[i:i + 2000]
                stmt = pg_insert(InstituicaoEnsino).values(lote).on_conflict_do_nothing(
                    index_elements=["co_entidade"]
                )
                session.execute(stmt)
            session.commit()

            total_importado += len(registros)
            print(f"Bloco {numero_bloco}: {len(registros)} instituições inseridas. Total: {total_importado}")

    importar_ufs_municipios(engine, ufs_dict, municipios_dict)
    print(f"Importação de instituições concluída. Total: {total_importado}")
    importar_cursos(engine)


if __name__ == "__main__":
    importar_dados()

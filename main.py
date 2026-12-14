import os
from pathlib import Path
import pandas as pd
from psycopg2.extras import execute_values
from dotenv import load_dotenv
from database import get_connection, criar_tabelas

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

ARQUIVO_CSV_UNIFICADO = PASTA_DADOS / "Tabela_Matricula_2025_V2.csv" if PASTA_DADOS else None
ARQUIVO_ESCOLA = PASTA_DADOS / "Tabela_Escola_2025.csv" if PASTA_DADOS else None
ARQUIVO_MATRICULA = PASTA_DADOS / "Tabela_Matricula_2025.csv" if PASTA_DADOS else None
ARQUIVO_CURSO_TECNICO = PASTA_DADOS / "Tabela_Curso_Tecnico_2025.csv" if PASTA_DADOS else None

UFS_PERMITIDAS = [
    "MA", "PI", "CE", "RN", "PB", "PE", "AL", "SE", "BA",
    "MG", "ES", "RJ", "SP"
]

COLUNAS = [
    "NO_ENTIDADE",
    "CO_ENTIDADE",
    "NO_UF",
    "SG_UF",
    "CO_UF",
    "NO_MUNICIPIO",
    "CO_MUNICIPIO",
    "NU_ANO_CENSO",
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
    colunas_mat = [
        "CO_ENTIDADE", "QT_MAT_BAS", "QT_MAT_INF", "QT_MAT_FUND",
        "QT_MAT_MED", "QT_MAT_PROF", "QT_MAT_EJA", "QT_MAT_ESP"
    ]
    partes = []
    for chunk in pd.read_csv(
        ARQUIVO_MATRICULA,
        sep=";",
        encoding="latin1",
        usecols=colunas_mat,
        chunksize=CHUNK_SIZE,
        low_memory=False
    ):
        partes.append(chunk)
    df = pd.concat(partes, ignore_index=True)
    return df.drop_duplicates(subset=["CO_ENTIDADE"])


def importar_cursos(conexao):
    if not ARQUIVO_CURSO_TECNICO or not ARQUIVO_CURSO_TECNICO.exists():
        print("Arquivo Tabela_Curso_Tecnico_2025.csv não encontrado.")
        return 0

    with conexao.cursor() as cursor:
        cursor.execute("SELECT co_entidade, id FROM tb_instituicao_ensino")
        mapa_ie = {str(row[0]): row[1] for row in cursor.fetchall()}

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
                cursos_unicos[co_curso] = (
                    co_curso,
                    str(row.NO_CURSO_EDUC_PROFISSIONAL),
                    to_int(row.ID_AREA_CURSO_PROFISSIONAL, None),
                    str(row.NO_AREA_CURSO_PROFISSIONAL) if pd.notna(row.NO_AREA_CURSO_PROFISSIONAL) else None
                )
            vinculos_brutos.append((
                mapa_ie[str(row.CO_ENTIDADE)],
                co_curso,
                int(row.NU_ANO_CENSO),
                to_int(row.QT_CURSO_TEC, 0),
                to_int(row.QT_MAT_CURSO_TEC, 0)
            ))

    with conexao.cursor() as cursor:
        if cursos_unicos:
            execute_values(
                cursor,
                """
                INSERT INTO tb_curso_tecnico (co_curso, nome, codigo_area, nome_area)
                VALUES %s
                ON CONFLICT (co_curso) DO NOTHING
                """,
                list(cursos_unicos.values())
            )

        cursor.execute("SELECT co_curso, id FROM tb_curso_tecnico")
        mapa_curso = {int(row[0]): row[1] for row in cursor.fetchall()}

        vinculos = [
            (ie_id, mapa_curso[co_curso], ano, qt_cursos, qt_mat)
            for ie_id, co_curso, ano, qt_cursos, qt_mat in vinculos_brutos
            if co_curso in mapa_curso
        ]

        if vinculos:
            execute_values(
                cursor,
                """
                INSERT INTO tb_instituicao_curso (
                    instituicao_ensino_id, curso_id, ano_censo, quantidade_cursos, quantidade_matriculas
                )
                VALUES %s
                ON CONFLICT (instituicao_ensino_id, curso_id, ano_censo) DO NOTHING
                """,
                vinculos,
                page_size=2000
            )
    conexao.commit()
    print(f"Importação de cursos concluída: {len(cursos_unicos)} cursos, {len(vinculos)} vínculos.")
    return len(vinculos)


def importar_dados():
    if not PASTA_DADOS or not PASTA_DADOS.exists():
        raise FileNotFoundError(f"Pasta de microdados não encontrada: {PASTA_DADOS}")

    conexao = get_connection()
    try:
        criar_tabelas(conexao, recriar=True)

        total_importado = 0
        codigos_vistos = set()

        if ARQUIVO_CSV_UNIFICADO and ARQUIVO_CSV_UNIFICADO.exists():
            blocos = pd.read_csv(
                ARQUIVO_CSV_UNIFICADO,
                sep=";",
                encoding="latin1",
                usecols=COLUNAS,
                chunksize=CHUNK_SIZE,
                low_memory=False
            )
            for numero_bloco, df in enumerate(blocos, start=1):
                df = df[df["SG_UF"].isin(UFS_PERMITIDAS)].copy()
                if df.empty:
                    continue
                df = df[COLUNAS].drop_duplicates(subset=["CO_ENTIDADE"])
                df["CO_ENTIDADE"] = df["CO_ENTIDADE"].astype(str)
                df = df[~df["CO_ENTIDADE"].isin(codigos_vistos)]
                if df.empty:
                    continue
                codigos_vistos.update(df["CO_ENTIDADE"].tolist())

                registros = [
                    (
                        str(row.NO_ENTIDADE),
                        str(row.CO_ENTIDADE),
                        str(row.NO_UF),
                        str(row.SG_UF),
                        int(row.CO_UF),
                        str(row.NO_MUNICIPIO),
                        int(row.CO_MUNICIPIO),
                        int(row.NU_ANO_CENSO),
                        to_int(row.QT_MAT_BAS),
                        to_int(row.QT_MAT_INF),
                        to_int(row.QT_MAT_FUND),
                        to_int(row.QT_MAT_MED),
                        to_int(row.QT_MAT_PROF),
                        to_int(row.QT_MAT_EJA),
                        to_int(row.QT_MAT_ESP),
                    )
                    for row in df.itertuples(index=False)
                ]

                with conexao.cursor() as cursor:
                    execute_values(
                        cursor,
                        """
                        INSERT INTO tb_instituicao_ensino (
                            no_entidade, co_entidade, no_uf, sg_uf, co_uf,
                            no_municipio, co_municipio, nu_ano_censo,
                            qt_mat_bas, qt_mat_inf, qt_mat_fund, qt_mat_med,
                            qt_mat_prof, qt_mat_eja, qt_mat_esp
                        )
                        VALUES %s
                        ON CONFLICT (co_entidade) DO NOTHING
                        """,
                        registros,
                        page_size=2000
                    )
                conexao.commit()
                total_importado += len(registros)
                print(f"Bloco {numero_bloco}: {len(registros)} instituições inseridas. Total: {total_importado}")

        elif ARQUIVO_ESCOLA and ARQUIVO_ESCOLA.exists() and ARQUIVO_MATRICULA and ARQUIVO_MATRICULA.exists():
            df_matriculas = carregar_matriculas()
            colunas_escola = [
                "NU_ANO_CENSO", "NO_ENTIDADE", "CO_ENTIDADE",
                "NO_UF", "SG_UF", "CO_UF", "NO_MUNICIPIO", "CO_MUNICIPIO"
            ]
            blocos = pd.read_csv(
                ARQUIVO_ESCOLA,
                sep=";",
                encoding="latin1",
                usecols=colunas_escola,
                chunksize=CHUNK_SIZE,
                low_memory=False
            )
            for numero_bloco, chunk in enumerate(blocos, start=1):
                filtrado = chunk[chunk["SG_UF"].isin(UFS_PERMITIDAS)].copy()
                if filtrado.empty:
                    continue
                merged = pd.merge(filtrado, df_matriculas, on="CO_ENTIDADE", how="inner")
                if merged.empty:
                    continue
                merged = merged[COLUNAS].drop_duplicates(subset=["CO_ENTIDADE"])
                merged["CO_ENTIDADE"] = merged["CO_ENTIDADE"].astype(str)
                merged = merged[~merged["CO_ENTIDADE"].isin(codigos_vistos)]
                if merged.empty:
                    continue
                codigos_vistos.update(merged["CO_ENTIDADE"].tolist())

                registros = [
                    (
                        str(row.NO_ENTIDADE),
                        str(row.CO_ENTIDADE),
                        str(row.NO_UF),
                        str(row.SG_UF),
                        int(row.CO_UF),
                        str(row.NO_MUNICIPIO),
                        int(row.CO_MUNICIPIO),
                        int(row.NU_ANO_CENSO),
                        to_int(row.QT_MAT_BAS),
                        to_int(row.QT_MAT_INF),
                        to_int(row.QT_MAT_FUND),
                        to_int(row.QT_MAT_MED),
                        to_int(row.QT_MAT_PROF),
                        to_int(row.QT_MAT_EJA),
                        to_int(row.QT_MAT_ESP),
                    )
                    for row in merged.itertuples(index=False)
                ]

                with conexao.cursor() as cursor:
                    execute_values(
                        cursor,
                        """
                        INSERT INTO tb_instituicao_ensino (
                            no_entidade, co_entidade, no_uf, sg_uf, co_uf,
                            no_municipio, co_municipio, nu_ano_censo,
                            qt_mat_bas, qt_mat_inf, qt_mat_fund, qt_mat_med,
                            qt_mat_prof, qt_mat_eja, qt_mat_esp
                        )
                        VALUES %s
                        ON CONFLICT (co_entidade) DO NOTHING
                        """,
                        registros,
                        page_size=2000
                    )
                conexao.commit()
                total_importado += len(registros)
                print(f"Bloco {numero_bloco}: {len(registros)} instituições inseridas. Total: {total_importado}")
        else:
            raise FileNotFoundError(f"Arquivos CSV não encontrados em: {PASTA_DADOS}")

        print(f"Importação de instituições concluída. Total: {total_importado}")
        importar_cursos(conexao)
    finally:
        conexao.close()


if __name__ == "__main__":
    importar_dados()

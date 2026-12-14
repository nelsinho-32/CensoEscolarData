import os
from pathlib import Path
import pandas as pd
from database import get_connection, criar_tabela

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

CHUNK_SIZE = 10_000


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


def importar_dados():
    if not PASTA_DADOS or not PASTA_DADOS.exists():
        raise FileNotFoundError(f"Pasta de microdados não encontrada: {PASTA_DADOS}")

    conexao = get_connection()
    try:
        criar_tabela(conexao)
        cursor = conexao.cursor()
        cursor.execute("SELECT co_entidade FROM tb_instituicao_ensino")
        codigos_vistos = {str(row[0]) for row in cursor.fetchall()}

        total_importado = 0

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
                        int(row.QT_MAT_BAS) if pd.notna(row.QT_MAT_BAS) else 0,
                        int(row.QT_MAT_INF) if pd.notna(row.QT_MAT_INF) else 0,
                        int(row.QT_MAT_FUND) if pd.notna(row.QT_MAT_FUND) else 0,
                        int(row.QT_MAT_MED) if pd.notna(row.QT_MAT_MED) else 0,
                        int(row.QT_MAT_PROF) if pd.notna(row.QT_MAT_PROF) else 0,
                        int(row.QT_MAT_EJA) if pd.notna(row.QT_MAT_EJA) else 0,
                        int(row.QT_MAT_ESP) if pd.notna(row.QT_MAT_ESP) else 0,
                    )
                    for row in df.itertuples(index=False)
                ]

                cursor.executemany("""
                    INSERT OR IGNORE INTO tb_instituicao_ensino (
                        no_entidade, co_entidade, no_uf, sg_uf, co_uf,
                        no_municipio, co_municipio, nu_ano_censo,
                        qt_mat_bas, qt_mat_inf, qt_mat_fund, qt_mat_med,
                        qt_mat_prof, qt_mat_eja, qt_mat_esp
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, registros)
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
                        int(row.QT_MAT_BAS) if pd.notna(row.QT_MAT_BAS) else 0,
                        int(row.QT_MAT_INF) if pd.notna(row.QT_MAT_INF) else 0,
                        int(row.QT_MAT_FUND) if pd.notna(row.QT_MAT_FUND) else 0,
                        int(row.QT_MAT_MED) if pd.notna(row.QT_MAT_MED) else 0,
                        int(row.QT_MAT_PROF) if pd.notna(row.QT_MAT_PROF) else 0,
                        int(row.QT_MAT_EJA) if pd.notna(row.QT_MAT_EJA) else 0,
                        int(row.QT_MAT_ESP) if pd.notna(row.QT_MAT_ESP) else 0,
                    )
                    for row in merged.itertuples(index=False)
                ]

                cursor.executemany("""
                    INSERT OR IGNORE INTO tb_instituicao_ensino (
                        no_entidade, co_entidade, no_uf, sg_uf, co_uf,
                        no_municipio, co_municipio, nu_ano_censo,
                        qt_mat_bas, qt_mat_inf, qt_mat_fund, qt_mat_med,
                        qt_mat_prof, qt_mat_eja, qt_mat_esp
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, registros)
                conexao.commit()
                total_importado += len(registros)
                print(f"Bloco {numero_bloco}: {len(registros)} instituições inseridas. Total: {total_importado}")
        else:
            raise FileNotFoundError(f"Arquivos CSV não encontrados em: {PASTA_DADOS}")

        print(f"Importação concluída. {total_importado} instituições inseridas.")
    finally:
        conexao.close()


if __name__ == "__main__":
    importar_dados()

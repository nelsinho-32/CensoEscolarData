import os
from datetime import datetime
from typing import Optional

from dotenv import load_dotenv
from sqlalchemy import (
    create_engine,
    Integer,
    SmallInteger,
    String,
    CHAR,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, Session

load_dotenv()


class Base(DeclarativeBase):
    pass


class Uf(Base):
    __tablename__ = "tb_uf"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    co_uf: Mapped[int] = mapped_column(SmallInteger, nullable=False, unique=True)
    no_uf: Mapped[str] = mapped_column(String(50), nullable=False)


class Municipio(Base):
    __tablename__ = "tb_municipio"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    co_municipio: Mapped[int] = mapped_column(Integer, nullable=False, unique=True)
    co_uf: Mapped[int] = mapped_column(SmallInteger, ForeignKey("tb_uf.co_uf"), nullable=False, index=True)
    no_municipio: Mapped[str] = mapped_column(String(100), nullable=False, index=True)


class InstituicaoEnsino(Base):
    __tablename__ = "tb_instituicao_ensino"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    no_entidade: Mapped[str] = mapped_column(String(255), nullable=False)
    co_entidade: Mapped[str] = mapped_column(String(20), nullable=False, unique=True, index=True)
    no_uf: Mapped[str] = mapped_column(String(255), nullable=False)
    sg_uf: Mapped[str] = mapped_column(CHAR(2), nullable=False)
    co_uf: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    no_municipio: Mapped[str] = mapped_column(String(255), nullable=False)
    co_municipio: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    nu_ano_censo: Mapped[int] = mapped_column(Integer, nullable=False)
    qt_mat_bas: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    qt_mat_inf: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    qt_mat_fund: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    qt_mat_med: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    qt_mat_prof: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    qt_mat_eja: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    qt_mat_esp: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    in_internet: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    in_biblioteca: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    in_laboratorio_informatica: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    in_quadra_esportes: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    in_acessibilidade_inexistente: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    in_agua_potavel: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    in_esgoto_inexistente: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.current_timestamp())
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class CursoTecnico(Base):
    __tablename__ = "tb_curso_tecnico"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    co_curso: Mapped[int] = mapped_column(Integer, nullable=False, unique=True)
    nome: Mapped[str] = mapped_column(String(200), nullable=False)
    codigo_area: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    nome_area: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)


class InstituicaoCurso(Base):
    __tablename__ = "tb_instituicao_curso"
    __table_args__ = (
        UniqueConstraint("instituicao_ensino_id", "curso_id", "ano_censo", name="uk_instituicao_curso"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    instituicao_ensino_id: Mapped[int] = mapped_column(ForeignKey("tb_instituicao_ensino.id"), nullable=False, index=True)
    curso_id: Mapped[int] = mapped_column(ForeignKey("tb_curso_tecnico.id"), nullable=False, index=True)
    ano_censo: Mapped[int] = mapped_column(Integer, nullable=False)
    quantidade_cursos: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=0)
    quantidade_matriculas: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=0)


def get_database_url():
    uri = os.getenv("SQLALCHEMY_DATABASE_URI")
    if uri:
        return uri
    host = os.getenv("DB_HOST", "localhost")
    port = os.getenv("DB_PORT", "5435")
    dbname = os.getenv("DB_NAME", "censoescolar")
    user = os.getenv("DB_USER", "postgres")
    password = os.getenv("DB_PASSWORD", "123456")
    return f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{dbname}"


def get_engine():
    return create_engine(get_database_url())


def get_session(engine):
    return Session(engine)


def criar_tabelas(engine, recriar=False):
    if recriar:
        Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)

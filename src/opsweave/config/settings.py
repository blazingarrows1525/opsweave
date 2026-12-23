"""Typed application and experiment configuration loading."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class OpsWeaveSettings(BaseSettings):
    """Runtime environment settings for OpsWeave."""

    model_config = SettingsConfigDict(
        env_prefix="OPSWEAVE_",
        env_file=".env",
        extra="ignore",
    )

    env: str = "development"
    log_level: str = "INFO"
    random_seed: int = 42
    data_dir: Path = Path("data")
    artifacts_dir: Path = Path("artifacts")
    experiments_dir: Path = Path("experiments")
    allow_remote_llm: bool = False
    ollama_base_url: str = "http://127.0.0.1:11434"


class DataConfig(BaseModel):
    """Configuration for downloading, validating, and preprocessing a dataset subset."""

    model_config = ConfigDict(extra="forbid")

    dataset_name: str
    source_dataset: str
    suite: str
    system_id: str
    system_name: str
    hf_repo_id: str
    hf_revision: str = Field(min_length=7)
    source_url: str
    licence: str
    usage_constraints: str
    allow_patterns: list[str] = Field(min_length=1)
    expected_case_count: int = Field(gt=0)
    expected_modalities: list[str] = Field(min_length=1)
    raw_dir: Path
    interim_dir: Path
    processed_dir: Path
    manifest_dir: Path
    manifest_id: str
    random_seed: int = 42
    max_retries: int = Field(default=3, ge=1, le=10)
    request_timeout_seconds: int = Field(default=60, ge=5, le=600)


class DetectorParams(BaseModel):
    """Hyperparameters for unsupervised M0/M1 metric detectors."""

    model_config = ConfigDict(extra="forbid")

    mad_epsilon: float = Field(default=1e-6, gt=0)
    min_normal_points: int = Field(default=10, ge=3)
    zscore_threshold: float = Field(default=3.5, gt=0)
    ewma_alpha: float = Field(default=0.2, gt=0, le=1)
    ewma_threshold: float = Field(default=3.0, gt=0)
    cusum_k: float = Field(default=0.5, ge=0)
    cusum_h: float = Field(default=5.0, gt=0)
    iforest_estimators: int = Field(default=100, ge=10)
    iforest_contamination: float = Field(default=0.05, gt=0, lt=0.5)


class SupervisedParams(BaseModel):
    """Hyperparameters for M4 metrics-only supervised candidate rankers."""

    model_config = ConfigDict(extra="forbid")

    logreg_c: float = Field(default=1.0, gt=0)
    logreg_max_iter: int = Field(default=1000, ge=100)
    lgbm_n_estimators: int = Field(default=120, ge=10)
    lgbm_learning_rate: float = Field(default=0.05, gt=0, le=1)
    lgbm_num_leaves: int = Field(default=7, ge=2)
    lgbm_min_child_samples: int = Field(default=15, ge=1)


class EvaluationConfig(BaseModel):
    """Configuration for M0/M1/M4 metrics-only baseline evaluation."""

    model_config = ConfigDict(extra="forbid")

    experiment_id: str
    data_config: Path
    processed_dir: Path
    output_dir: Path
    artifacts_dir: Path
    random_seed: int = 42
    cv_folds: int = Field(default=5, ge=2, le=20)
    bootstrap_samples: int = Field(default=1000, ge=100)
    detector_params: DetectorParams = Field(default_factory=DetectorParams)
    supervised_params: SupervisedParams = Field(default_factory=SupervisedParams)
    infra_noise_prefixes: list[str] = Field(default_factory=list)


def load_yaml_model[T: BaseModel](path: Path, model_cls: type[T]) -> T:
    """Load a YAML file and strictly validate it into a Pydantic model."""
    raw: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        msg = f"Expected mapping at top level of YAML config: {path}"
        raise ValueError(msg)
    return model_cls.model_validate(raw)

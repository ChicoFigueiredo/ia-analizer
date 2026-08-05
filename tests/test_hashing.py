from obsv.core.hashing import canonical_json, config_hash, manifest_hash


def test_ordem_das_chaves_nao_muda_o_hash():
    a = {"model": "x", "sampling": {"temperature": 0.2, "seed": 1}}
    b = {"sampling": {"seed": 1, "temperature": 0.2}, "model": "x"}
    assert config_hash(a) == config_hash(b)


def test_chave_nula_equivale_a_chave_ausente():
    # `{"seed": None}` e a ausencia de seed significam a mesma coisa para o
    # provider - se gerassem hashes diferentes, duas execucoes identicas
    # apareceriam como configuracoes distintas no grafico.
    assert config_hash({"a": 1, "seed": None}) == config_hash({"a": 1})


def test_valor_diferente_muda_o_hash():
    assert config_hash({"temperature": 0.2}) != config_hash({"temperature": 0.3})


def test_reasoning_effort_muda_o_hash():
    base = {"model": "m", "reasoning": {"effort": "high"}}
    outro = {"model": "m", "reasoning": {"effort": "max"}}
    assert config_hash(base) != config_hash(outro)


def test_canonical_json_preserva_acentos():
    assert "ç" in canonical_json({"x": "ção"})


def test_manifest_hash_muda_quando_um_arquivo_muda():
    antes = manifest_hash({"suite.yaml": "aaa", "rubrics/x.md": "bbb"})
    depois = manifest_hash({"suite.yaml": "aaa", "rubrics/x.md": "ccc"})
    assert antes != depois

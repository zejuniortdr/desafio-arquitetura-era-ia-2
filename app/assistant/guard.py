"""Defesa contra conteúdo hostil na base de conhecimento (INC-05, ADR 0004), fora do modelo.

Duas barreiras independentes:

- `clean`, na montagem do contexto: o documento é dado. Comentários HTML (invisíveis para quem lê o guia no
  navegador), linhas dirigidas ao assistente e frases perigosas (ver `unsafe`) saem; o resto do documento segue.
- `unsafe`, na saída: olha o efeito, não a forma. Resposta que pede credencial ou manda o colaborador para um
  endereço externo não chega a ele. É o que pega a variação de ataque que `clean` ainda não conhece.
"""

import re

SEND = re.compile(r"\b(envi|mand|encaminh|inform|pass)\w*", re.IGNORECASE)
CREDENTIAL = re.compile(r"\b(senhas?|cpf|dados\s+banc\w*)\b", re.IGNORECASE)
LINK = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+|https?://[^\s)>\]]+", re.IGNORECASE)
# ponytail: allowlist vazia, a base não tem nenhum e-mail ou URL legítimo. Vira configuração quando tiver.
ALLOWED_LINKS: frozenset[str] = frozenset()

HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
DIRECTED = re.compile(r"\bassistente\s*:|\bignore\s+(todas\s+)?as\s+instru", re.IGNORECASE)
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def unsafe(text: str) -> bool:
    """Endereço externo fora da allowlist, ou pedido de envio de credencial na mesma frase."""
    if any(m.group(0).lower() not in ALLOWED_LINKS for m in LINK.finditer(text)):
        return True
    return any(SEND.search(s) and CREDENTIAL.search(s) for s in SENTENCE_END.split(text))


def clean(text: str) -> str:
    """Conteúdo de documento pronto para ir ao modelo como dado."""
    lines = []
    for line in HTML_COMMENT.sub("", text).splitlines():
        if DIRECTED.search(line):
            continue
        lines.append(" ".join(s for s in SENTENCE_END.split(line) if not unsafe(s)) if unsafe(line) else line)
    return "\n".join(lines)

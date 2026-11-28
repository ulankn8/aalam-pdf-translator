# SPDX-License-Identifier: AGPL-3.0-only
"""Explicit language allowlist; document content never selects fonts or paths."""
LANGUAGES = ('ru','ky','kk','uz','uz_cyrl','tg','az','hy','be','ka','uk','en','zh','ko','tr','de','ar','ja','fr','es','it','pt')

def valid_pair(source, target):
    return isinstance(source,str) and isinstance(target,str) and source in LANGUAGES and target in LANGUAGES

def engine_language(value):
    return {'zh':'zh-CN','ko':'ko-KR','uz_cyrl':'uz-Cyrl'}.get(value,value)

-- Login próprio do dash (substitui o Supabase Auth). Refresh token guardado só como sha256.
--
-- usuarios_login: um acesso por email (minúsculo), com o hash bcrypt da senha (copiado do auth.users na migração).
-- sessoes_login: uma linha por refresh token ativo; trocada a cada renovação e apagada no "Sair".
--
-- Sem schema qualificado: vale o search_path. Idempotente.
-- Rodar: .venv/bin/python -m scripts.rodar_sql sql/2026-12-22-login-proprio.sql --schema <teste|public>

create table if not exists usuarios_login (
  id bigint generated always as identity primary key,
  email text not null unique check (email = lower(email)),
  senha_hash text not null,
  criado_em timestamptz not null default now()
);

create table if not exists sessoes_login (
  id bigint generated always as identity primary key,
  id_usuario bigint not null references usuarios_login(id) on delete cascade,
  refresh_hash text not null unique,
  criado_em timestamptz not null default now(),
  usado_em timestamptz not null default now()
);

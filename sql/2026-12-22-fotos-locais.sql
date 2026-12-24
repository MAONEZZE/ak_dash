-- Fotos saem do bucket fotos_dash (Supabase) e passam a ser servidas pelo front, em ak_dash_page/public/fotos/.
--
-- Mapeado por nome, e não pelo nome do arquivo no bucket, porque as fotos locais não batem 1:1 com ele:
-- vieram todas em .jpeg, Jacob e Letícia ficaram sem foto e Lucas ganhou uma. O Avatar não tem fallback
-- para imagem quebrada, então quem não tem arquivo local precisa ficar com imagem_url nulo (cai na inicial).
--
-- Sem schema qualificado: vale o search_path. Idempotente.
-- Rodar: .venv/bin/python -m scripts.rodar_sql sql/2026-12-22-fotos-locais.sql --schema <teste|public>

update users set imagem_url = null where imagem_url like '%supabase.co%';

update users u
set imagem_url = '/fotos/' || f.arquivo
from (values
  ('Alex', 'alex.jpeg'),
  ('Duda', 'duda.jpeg'),
  ('Jennifer', 'jennifer.jpeg'),
  ('Jonathan', 'jonathan.jpeg'),
  ('Juca', 'juca.jpeg'),
  ('Lucas', 'lucas.jpeg'),
  ('Mariana', 'mariana.jpeg')
) as f(nome, arquivo)
where u.nome = f.nome;

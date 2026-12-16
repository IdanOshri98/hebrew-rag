begin;

create schema if not exists extensions;
create extension if not exists vector with schema extensions;

create table public.chunks (
    id text primary key,
    text text not null,
    title text not null,
    url text not null,
    section text not null,
    embedding extensions.vector(1536) not null
);

create table public.chunks_300 (like public.chunks including all);
create table public.chunks_900 (like public.chunks including all);

alter table public.chunks
add column fts tsvector generated always as (
    to_tsvector('english'::regconfig, coalesce(text, ''))
) stored;

alter table public.chunks_300 enable row level security;
alter table public.chunks_900 enable row level security;

create index chunks_fts_idx
on public.chunks using gin (fts);

create index chunks_embedding_hnsw_idx
on public.chunks using hnsw (embedding extensions.vector_cosine_ops);

create index chunks_300_embedding_idx
on public.chunks_300 using hnsw (embedding extensions.vector_cosine_ops);

create index chunks_900_embedding_idx
on public.chunks_900 using hnsw (embedding extensions.vector_cosine_ops);

create or replace function public.match_chunks(
    query_embedding extensions.vector,
    match_count integer default 5
)
returns table (
    id text, text text, title text, url text, section text,
    distance double precision
)
language sql
stable
as $$
    select c.id, c.text, c.title, c.url, c.section,
           c.embedding operator(extensions.<=>) query_embedding as distance
    from public.chunks as c
    order by distance
    limit match_count;
$$;

create or replace function public.match_chunks_300(
    query_embedding extensions.vector,
    match_count integer default 5
)
returns table (
    id text, text text, title text, url text, section text,
    distance double precision
)
language sql
stable
as $$
    select c.id, c.text, c.title, c.url, c.section,
           c.embedding operator(extensions.<=>) query_embedding as distance
    from public.chunks_300 as c
    order by distance
    limit match_count;
$$;

create or replace function public.match_chunks_900(
    query_embedding extensions.vector,
    match_count integer default 5
)
returns table (
    id text, text text, title text, url text, section text,
    distance double precision
)
language sql
stable
as $$
    select c.id, c.text, c.title, c.url, c.section,
           c.embedding operator(extensions.<=>) query_embedding as distance
    from public.chunks_900 as c
    order by distance
    limit match_count;
$$;

create or replace function public.match_chunks_hybrid(
    query_text text,
    query_embedding extensions.vector,
    match_count integer default 5
)
returns table (
    id text, text text, title text, url text, section text,
    rrf_score double precision
)
language sql
stable
as $$
    with search_terms as (
        select websearch_to_tsquery('english', query_text) as terms
    ),
    keyword_matches as (
        select c.id,
               row_number() over (
                   order by ts_rank_cd(c.fts, s.terms) desc, c.id
               ) as rank
        from public.chunks as c
        cross join search_terms as s
        where c.fts @@ s.terms
        order by rank
        limit (match_count * 2)
    ),
    vector_matches as (
        select m.id,
               row_number() over (order by m.distance, m.id) as rank
        from public.match_chunks(query_embedding, match_count * 2) as m
    ),
    ranked_matches as (
        select id, rank from keyword_matches
        union all
        select id, rank from vector_matches
    ),
    fused as (
        select id, sum(1.0::double precision / (50 + rank)) as score
        from ranked_matches
        group by id
    )
    select c.id, c.text, c.title, c.url, c.section, f.score
    from fused as f
    join public.chunks as c on c.id = f.id
    order by f.score desc, c.id
    limit match_count;
$$;

commit;
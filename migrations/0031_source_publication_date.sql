ALTER TABLE public_sources ADD COLUMN published_date TEXT;
CREATE INDEX public_sources_published ON public_sources(published_date DESC, id);

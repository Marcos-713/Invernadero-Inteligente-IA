-- CREACIÓN DE BASE DE DATOS Y TABLA DE LECTURAS
CREATE DATABASE invernadero WITH OWNER = postgres ENCODING = 'UTF8';
CREATE TABLE IF NOT EXISTS public.lecturas(
    "timestamp" TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    temperatura NUMERIC,
    humedad NUMERIC,
    humedad_suelo NUMERIC,
    co2 NUMERIC,
    CONSTRAINT lecturas_pkey PRIMARY KEY ("timestamp")
);

CREATE TABLE IF NOT EXISTS productos (
    id TEXT PRIMARY KEY NOT NULL,
    nombre TEXT NOT NULL,
    unidad TEXT NOT NULL
        CHECK (unidad IN ('unidad', 'bolsa', 'caja', 'metro')),
    precio_centavos INTEGER NOT NULL    
        CHECK (precio_centavos >= 0)
);
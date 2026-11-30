CREATE TABLE IF NOT EXISTS productos (
    id TEXT PRIMARY KEY NOT NULL,
    nombre TEXT NOT NULL,
    unidad TEXT NOT NULL
        CHECK (unidad IN ('unidad', 'bolsa', 'caja', 'metro')),
    precio_centavos INTEGER NOT NULL    
        CHECK (precio_centavos >= 0)
);

CREATE TABLE IF NOT EXISTS pedidos (
    id TEXT PRIMARY KEY NOT NULL,
    canal TEXT NOT NULL
        CHECK (canal IN ('cli', 'whatsapp')),
    remitente_id TEXT NOT NULL,
    mensaje_original TEXT NOT NULL,
    estado TEXT NOT NULL DEFAULT 'recibido'
        CHECK (estado IN (
            'recibido',
            'procesando',
            'pendiente_revision',
            'confirmado',
            'fallido'
        )),
    revision INTEGER NOT NULL DEFAULT 1
        CHECK (revision >= 1),
    creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
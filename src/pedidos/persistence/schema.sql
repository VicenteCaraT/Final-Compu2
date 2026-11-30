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

CREATE TABLE IF NOT EXISTS items_pedido (
    pedido_id TEXT NOT NULL,
    linea INTEGER NOT NULL CHECK (linea >= 1),
    mencion_original TEXT NOT NULL,
    producto_id TEXT,
    cantidad TEXT,
    unidad TEXT
        CHECK (unidad IN ('unidad', 'bolsa', 'caja', 'metro')),
    precio_unitario_centavos INTEGER
        CHECK (precio_unitario_centavos >= 0),
    
    PRIMARY KEY (pedido_id, linea),
    FOREIGN KEY (pedido_id)
        REFERENCES pedidos(id) ON DELETE CASCADE,
    FOREIGN KEY (producto_id)
        REFERENCES productos(id)
);

CREATE TABLE IF NOT EXISTS operaciones (
    canal TEXT NOT NULL
        CHECK (canal IN ('cli', 'whatsapp')),
    remitente_id TEXT NOT NULL,
    clave_idempotencia TEXT NOT NULL,
    comando TEXT NOT NULL,
    contenido_hash TEXT NOT NULL,
    resultado_json TEXT NOT NULL,
    creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (canal, remitente_id, clave_idempotencia)
);

CREATE TABLE IF NOT EXISTS alias_productos (
    alias_normalizado TEXT NOT NULL
        CHECK (length(trim(alias_normalizado)) > 0),
    producto_id TEXT NOT NULL,

    PRIMARY KEY (alias_normalizado, producto_id),
    FOREIGN KEY (producto_id)
        REFERENCES productos(id) ON DELETE CASCADE
);
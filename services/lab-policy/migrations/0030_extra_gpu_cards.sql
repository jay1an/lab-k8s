ALTER TABLE reservations ADD COLUMN IF NOT EXISTS extra_gpu_cards integer NOT NULL DEFAULT 0;

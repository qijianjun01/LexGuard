-- Existing tasks were created using the software developer review path.
ALTER TABLE tasks
    ADD COLUMN contract_type text NOT NULL DEFAULT 'software',
    ADD COLUMN perspective text NOT NULL DEFAULT 'developer',
    ADD CONSTRAINT valid_review_profile CHECK (
        (contract_type = 'software' AND perspective = 'developer') OR
        (contract_type = 'lease' AND perspective IN ('tenant', 'landlord'))
    );

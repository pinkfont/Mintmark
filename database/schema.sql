CREATE TABLE "tenant_62e04657-093f-4395-8c28-33ee1ea858fa_schema"."change_requests" (
    "id" bigint NOT NULL,
    "source" text NOT NULL,
    "target_entry" text NOT NULL,
    "section" text NOT NULL,
    "proposed_line" text,
    "old_line" text,
    "evidence" text,
    "reason" text,
    "verdict_id" bigint,
    "original_text" text,
    "edited_text" text,
    "status" text NOT NULL DEFAULT 'pending'::text,
    "gatekeeper_reason" text,
    "decided_by" text,
    "created_at" timestamp with time zone NOT NULL DEFAULT now(),
    "decided_at" timestamp with time zone,
    "undoes" text
);
ALTER TABLE "tenant_62e04657-093f-4395-8c28-33ee1ea858fa_schema"."change_requests" ADD CONSTRAINT "change_requests_pkey" PRIMARY KEY (id);
CREATE INDEX cr_status_idx ON "tenant_62e04657-093f-4395-8c28-33ee1ea858fa_schema".change_requests USING btree (status);

CREATE TABLE "tenant_62e04657-093f-4395-8c28-33ee1ea858fa_schema"."demo_seed" (
    "key" text NOT NULL,
    "value" jsonb NOT NULL
);
ALTER TABLE "tenant_62e04657-093f-4395-8c28-33ee1ea858fa_schema"."demo_seed" ADD CONSTRAINT "demo_seed_pkey" PRIMARY KEY (key);

CREATE TABLE "tenant_62e04657-093f-4395-8c28-33ee1ea858fa_schema"."house_standard" (
    "id" integer NOT NULL,
    "content" text NOT NULL,
    "version" integer NOT NULL DEFAULT 1,
    "updated_at" timestamp with time zone NOT NULL DEFAULT now()
);
ALTER TABLE "tenant_62e04657-093f-4395-8c28-33ee1ea858fa_schema"."house_standard" ADD CONSTRAINT "house_standard_pkey" PRIMARY KEY (id);

CREATE TABLE "tenant_62e04657-093f-4395-8c28-33ee1ea858fa_schema"."learned_cases" (
    "id" bigint NOT NULL DEFAULT nextval('learned_cases_id_seq'::regclass),
    "created_at" timestamp with time zone DEFAULT now(),
    "source" text,
    "draft_id" text,
    "inbound" text,
    "draft_body" text,
    "mintmark_sent" text,
    "founder_text" text,
    "expected_outcome" text,
    "finding_type" text
);
ALTER TABLE "tenant_62e04657-093f-4395-8c28-33ee1ea858fa_schema"."learned_cases" ADD CONSTRAINT "learned_cases_pkey" PRIMARY KEY (id);

CREATE TABLE "tenant_62e04657-093f-4395-8c28-33ee1ea858fa_schema"."recovery_incidents" (
    "id" integer NOT NULL,
    "data" jsonb NOT NULL,
    "updated_at" timestamp with time zone NOT NULL DEFAULT now()
);
ALTER TABLE "tenant_62e04657-093f-4395-8c28-33ee1ea858fa_schema"."recovery_incidents" ADD CONSTRAINT "recovery_incidents_pkey" PRIMARY KEY (id);

CREATE TABLE "tenant_62e04657-093f-4395-8c28-33ee1ea858fa_schema"."verdicts" (
    "id" bigint NOT NULL,
    "draft_id" text NOT NULL,
    "agent" text,
    "type" text,
    "recipient" text,
    "verdict" text NOT NULL,
    "mintmarked" boolean NOT NULL DEFAULT false,
    "findings" jsonb NOT NULL DEFAULT '[]'::jsonb,
    "verified" jsonb NOT NULL DEFAULT '[]'::jsonb,
    "fixed_body" text,
    "checked_at" date,
    "created_at" timestamp with time zone NOT NULL DEFAULT now(),
    "status" text NOT NULL DEFAULT 'open'::text,
    "draft_body" text,
    "holding_sent_at" timestamp with time zone,
    "deleted_sentences" jsonb,
    "returned_reason" text,
    "inbound" text,
    "first_name" text
);
ALTER TABLE "tenant_62e04657-093f-4395-8c28-33ee1ea858fa_schema"."verdicts" ADD CONSTRAINT "verdicts_pkey" PRIMARY KEY (id);
ALTER TABLE "tenant_62e04657-093f-4395-8c28-33ee1ea858fa_schema"."verdicts" ADD CONSTRAINT "verdicts_verdict_check" CHECK ((verdict = ANY (ARRAY['pass'::text, 'fix'::text, 'block'::text, 'returned'::text])));
CREATE INDEX verdicts_draft_id_idx ON "tenant_62e04657-093f-4395-8c28-33ee1ea858fa_schema".verdicts USING btree (draft_id);
CREATE INDEX verdicts_verdict_idx ON "tenant_62e04657-093f-4395-8c28-33ee1ea858fa_schema".verdicts USING btree (verdict);


# Musical Tables development

Use the current project directory for all work. Read IMPLEMENTATION_STATUS.md for the handoff and DEVELOPMENT_BRIEF.md for the full master specification. The neighboring Musical-Tables directory is an earlier prototype. Preserve it and all originals under Photoes.

Keep public locale order hy, en, ru, with English as the default fallback. Localize customer-facing copy. The event address determines Los Angeles catering eligibility. Use America/Los_Angeles for catering and Los Angeles classes, and Asia/Yerevan for Yerevan classes.

Use integer minor units, explicit currencies and server-owned prices. Preserve the order snapshot at booking. Hold capacity inside the same transaction as order creation. Require verified, idempotent payment records before confirming a paid reservation. Use test payments and explicitly labeled fixtures during development. Keep production disabled until business configuration and integrations are approved and verified.

Create image derivatives in public and maintain IMAGE_MANIFEST.json. Use neutral placeholders where no matching photograph has been verified.

Run the regression suite from the repository root with `python3 -m unittest discover -s tests -v`. Update IMPLEMENTATION_STATUS.md when adding or changing business capabilities.

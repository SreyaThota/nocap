// The API client. Every type comes from schema.d.ts, which is generated from contracts/openapi.yaml
// (`npm run generate`; `npm run check` fails when it is out of date).
import createClient from "openapi-fetch";

import type { components, paths } from "./schema";

export const api = createClient<paths>({ baseUrl: "" });

type Schemas = components["schemas"];
// The client hands the fixed list of three steps back as a plain list, so the type says that much.
export type CheckStatus = Omit<Schemas["CheckStatus"], "steps"> & { steps: Schemas["Step"][] };
export type CheckResult = Schemas["CheckResult"];
export type Finding = Schemas["Finding"];
export type Hint = Schemas["Hint"];
export type Outcome = Schemas["Outcome"];
export type CorrectionDraft = Schemas["CorrectionDraft"];

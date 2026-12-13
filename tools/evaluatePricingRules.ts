import fs from "node:fs";
import path from "node:path";
import { ZenEngine } from "@gorules/zen-engine";
import { z } from "zod";

const engine = new ZenEngine();
const RULES_PATH = path.resolve("rules/pricing-rules.json");

export default {
  description:
    "Evaluate conditional wedding vendor pricing (per-plate thresholds, overtime, pending balance) using GoRules Zen Engine.",
  inputSchema: z.object({
    guests: z.number().default(0),
    threshold_pax: z.number().default(0),
    base_rate: z.number().default(0),
    extra_rate: z.number().default(0),
    overtimeHours: z.number().default(0),
    extraHourRate: z.number().default(0),
    paidAmt: z.number().default(0),
  }),
  execute: async (input: any) => {
    const content = fs.readFileSync(RULES_PATH);
    const decision = engine.createDecision(content);
    const { result } = await decision.evaluate(input);
    return result;
  },
};

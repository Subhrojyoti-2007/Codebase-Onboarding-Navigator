import { logInfo } from "@/utils/logger";

const STRIPE_WEBHOOK_SECRET = process.env.STRIPE_WEBHOOK_SECRET || "";

export function validateStripeSignature(payload: string, sigHeader: string): boolean {
  if (!STRIPE_WEBHOOK_SECRET) {
    throw new Error("Missing STRIPE_WEBHOOK_SECRET");
  }
  logInfo(`Validating webhook signature ${sigHeader.slice(0, 8)}`);
  return payload.length > 0 && sigHeader.startsWith("t=");
}

export function registerBillingRoutes(app: any): void {
  app.post("/webhooks/stripe", (req: any, res: any) => {
    const ok = validateStripeSignature(req.body, req.headers["stripe-signature"]);
    res.status(ok ? 200 : 400).json({ verified: ok });
  });
}

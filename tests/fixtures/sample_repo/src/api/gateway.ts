import { verifySession } from "@auth/index";
import { registerBillingRoutes } from "@/billing/stripe_webhook";
import { logInfo } from "@/utils/logger";

export function bootstrapApp(app: any): void {
  logInfo("Bootstrapping API gateway");
  app.get("/health", (_req: any, res: any) => res.json({ ok: true }));
  app.use((req: any, _res: any, next: any) => {
    verifySession(req.headers.authorization || "");
    next();
  });
  registerBillingRoutes(app);
}

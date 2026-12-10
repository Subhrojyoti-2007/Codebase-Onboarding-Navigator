import { bootstrapApp } from "@/api/gateway";
import { logInfo } from "@/utils/logger";

export function main(): void {
  const app = { get: () => {}, post: () => {}, use: () => {} };
  logInfo("Starting server");
  bootstrapApp(app);
}

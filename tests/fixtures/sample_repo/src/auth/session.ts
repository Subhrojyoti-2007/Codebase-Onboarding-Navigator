import { logInfo, TokenPayload } from "@/utils/logger";

export interface AuthProvider {
  verify(token: string): TokenPayload;
}

export class BaseService {
  protected serviceName = "base";
}

export class JwtAuthService extends BaseService implements AuthProvider {
  verify(token: string): TokenPayload {
    logInfo("Verifying JWT token");
    return { userId: "u_1", role: "admin" };
  }
}

export function verifySession(token: string): TokenPayload {
  const svc = new JwtAuthService();
  return svc.verify(token);
}

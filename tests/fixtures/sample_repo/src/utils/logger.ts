export function logInfo(message: string): void {
  console.log(`[INFO] ${message}`);
}

export interface TokenPayload {
  userId: string;
  role: string;
}

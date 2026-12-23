import { MAX_MESSAGE_CHARS } from "./bridge";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export class InvalidInput extends Error {}

export function uuid(value: unknown, name: string): string {
  if (typeof value !== "string" || !UUID.test(value)) throw new InvalidInput(`${name} must be a UUID`);
  return value.toLowerCase();
}

export function messageText(value: unknown): string {
  if (typeof value !== "string") throw new InvalidInput("message must be text");
  if (value.trim().length === 0) throw new InvalidInput("message is empty");
  if (value.length > MAX_MESSAGE_CHARS) throw new InvalidInput(`message exceeds ${MAX_MESSAGE_CHARS} characters`);
  return value;
}

/** The API URL must stay on loopback; the main process refuses to send the token anywhere else. */
export function loopbackUrl(value: string): URL {
  const url = new URL(value);
  if (url.protocol !== "http:" || !["127.0.0.1", "localhost", "[::1]"].includes(url.hostname)) {
    throw new InvalidInput("VOID_API_URL must be http on loopback");
  }
  return url;
}

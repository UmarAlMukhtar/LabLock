const storageKey = "lablock.oauth";
const clientId = process.env.NEXT_PUBLIC_COGNITO_CLIENT_ID;
const domain = process.env.NEXT_PUBLIC_COGNITO_DOMAIN;
export const cognitoEnabled = Boolean(domain && clientId);

function encode(buffer: ArrayBuffer | Uint8Array<ArrayBuffer>) {
  return btoa(String.fromCharCode(...new Uint8Array(buffer))).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "");
}

function endpoint(path: string) {
  if (!domain || !clientId) throw new Error("Cognito sign-in is unavailable.");
  const url = new URL(path, domain);
  if (url.protocol !== "https:") throw new Error("Cognito must use HTTPS.");
  return url;
}

function callback() {
  return new URL("/auth/callback", location.origin).href;
}

export async function startCognito() {
  const url = endpoint("/oauth2/authorize");
  const state = encode(crypto.getRandomValues(new Uint8Array(24)));
  const verifier = encode(crypto.getRandomValues(new Uint8Array(32)));
  const challenge = encode(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier)));
  sessionStorage.setItem(storageKey, JSON.stringify({ state, verifier, at: Date.now() }));
  url.search = new URLSearchParams({
    client_id: clientId!,
    redirect_uri: callback(),
    response_type: "code",
    scope: "openid",
    state,
    code_challenge: challenge,
    code_challenge_method: "S256",
  }).toString();
  location.assign(url.href);
}

export async function finishCognito(search: string): Promise<{ value: string; expiresIn: number }> {
  const url = endpoint("/oauth2/token");
  const query = new URLSearchParams(search);
  const saved = sessionStorage.getItem(storageKey);
  sessionStorage.removeItem(storageKey);
  if (!saved || !query.get("code") || query.has("error")) throw new Error("Start a new sign-in to continue.");
  const { state, verifier, at } = JSON.parse(saved);
  if (typeof state !== "string" || typeof verifier !== "string" || typeof at !== "number" ||
      Date.now() - at > 15 * 60 * 1000 || query.get("state") !== state) {
    throw new Error("This sign-in attempt expired or is invalid. Start a new sign-in.");
  }
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      grant_type: "authorization_code",
      code: query.get("code")!,
      client_id: clientId!,
      code_verifier: verifier,
      redirect_uri: callback(),
    }),
  });
  if (!response.ok) throw new Error("Cognito could not verify this sign-in.");
  const data = await response.json();
  if (typeof data.access_token !== "string" || data.token_type?.toLowerCase() !== "bearer" ||
      typeof data.expires_in !== "number" || data.expires_in <= 0) {
    throw new Error("Cognito did not return an access token.");
  }
  return { value: data.access_token, expiresIn: data.expires_in };
}

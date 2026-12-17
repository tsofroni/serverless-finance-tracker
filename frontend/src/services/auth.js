// Sign-in through the Amazon Cognito Hosted UI using the OAuth 2.0
// Authorization Code flow with PKCE (no client secret in the browser).
// The ID token is sent to API Gateway, whose Cognito authorizer verifies it
// and hands the user's `sub` claim to the Lambda functions.

const {
  VITE_COGNITO_DOMAIN,
  VITE_COGNITO_CLIENT_ID,
  VITE_COGNITO_REDIRECT_URI,
  VITE_COGNITO_LOGOUT_URI,
  VITE_COGNITO_SCOPE = "openid email",
} = import.meta.env;

const TOKEN_KEY = "finance_id_token";
const VERIFIER_KEY = "finance_pkce_verifier";
// Treat tokens as expired slightly early so a request never leaves with a
// token that expires in flight.
const EXPIRY_MARGIN_SECONDS = 60;

export const isAuthConfigured = () =>
  Boolean(VITE_COGNITO_DOMAIN && VITE_COGNITO_CLIENT_ID && VITE_COGNITO_REDIRECT_URI);

// --- PKCE helpers ---------------------------------------------------------

function base64UrlEncode(bytes) {
  let binary = "";
  bytes.forEach((b) => {
    binary += String.fromCharCode(b);
  });
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function generateCodeVerifier() {
  const random = new Uint8Array(32);
  crypto.getRandomValues(random);
  return base64UrlEncode(random); // 43 characters, within the RFC 7636 range
}

async function generateCodeChallenge(verifier) {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier));
  return base64UrlEncode(new Uint8Array(digest));
}

// --- Token storage ----------------------------------------------------------

function decodeJwtPayload(token) {
  try {
    const payload = token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
    const json = decodeURIComponent(
      atob(payload)
        .split("")
        .map((c) => `%${c.charCodeAt(0).toString(16).padStart(2, "0")}`)
        .join("")
    );
    return JSON.parse(json);
  } catch {
    return null;
  }
}

/** The stored ID token, or null if there is none or it has expired. */
export function getIdToken() {
  const token = localStorage.getItem(TOKEN_KEY);
  if (!token) return null;
  const claims = decodeJwtPayload(token);
  if (!claims?.exp || claims.exp - EXPIRY_MARGIN_SECONDS < Date.now() / 1000) {
    localStorage.removeItem(TOKEN_KEY);
    return null;
  }
  return token;
}

/** Display information about the signed-in user (from the ID token). */
export function getCurrentUser() {
  const token = getIdToken();
  if (!token) return null;
  const claims = decodeJwtPayload(token);
  return { email: claims.email || claims["cognito:username"] || "Signed in" };
}

export function clearSession() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(VERIFIER_KEY);
}

// --- Flow -------------------------------------------------------------------

export async function login() {
  const verifier = generateCodeVerifier();
  localStorage.setItem(VERIFIER_KEY, verifier);

  const params = new URLSearchParams({
    client_id: VITE_COGNITO_CLIENT_ID,
    response_type: "code",
    scope: VITE_COGNITO_SCOPE,
    redirect_uri: VITE_COGNITO_REDIRECT_URI,
    code_challenge_method: "S256",
    code_challenge: await generateCodeChallenge(verifier),
  });
  window.location.assign(`${VITE_COGNITO_DOMAIN}/login?${params}`);
}

export function logout() {
  clearSession();
  const params = new URLSearchParams({
    client_id: VITE_COGNITO_CLIENT_ID,
    logout_uri: VITE_COGNITO_LOGOUT_URI || VITE_COGNITO_REDIRECT_URI,
  });
  window.location.assign(`${VITE_COGNITO_DOMAIN}/logout?${params}`);
}

let pendingRedirect = null;

/**
 * If Cognito just redirected back with ?code=..., exchange it for tokens.
 * Resolves to true when a new session was stored. Removes the code from the
 * URL either way so a page refresh doesn't try to reuse it.
 *
 * Authorization codes are single-use, so repeated calls (React StrictMode
 * runs effects twice in development) share the first exchange.
 */
export function completeLoginFromRedirect() {
  pendingRedirect ??= exchangeCodeFromRedirect();
  return pendingRedirect;
}

async function exchangeCodeFromRedirect() {
  const url = new URL(window.location.href);
  const code = url.searchParams.get("code");
  const oauthError = url.searchParams.get("error_description") || url.searchParams.get("error");
  if (!code && !oauthError) return false;

  url.searchParams.delete("code");
  url.searchParams.delete("state");
  url.searchParams.delete("error");
  url.searchParams.delete("error_description");
  window.history.replaceState({}, document.title, url.pathname + url.search);

  if (oauthError) throw new Error(`Sign-in failed: ${oauthError}`);

  const verifier = localStorage.getItem(VERIFIER_KEY);
  localStorage.removeItem(VERIFIER_KEY);
  if (!verifier) throw new Error("Sign-in session expired. Please sign in again.");

  const response = await fetch(`${VITE_COGNITO_DOMAIN}/oauth2/token`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      grant_type: "authorization_code",
      client_id: VITE_COGNITO_CLIENT_ID,
      code,
      redirect_uri: VITE_COGNITO_REDIRECT_URI,
      code_verifier: verifier,
    }),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok || !data.id_token) {
    throw new Error(`Sign-in failed: ${data.error_description || data.error || `HTTP ${response.status}`}`);
  }

  localStorage.setItem(TOKEN_KEY, data.id_token);
  return true;
}

// What to send back once the login form succeeds.
const ORIGIN = "https://app.invalid";

function safeNext(next) {
  if (typeof next !== "string" || !next) return "/";
  try {
    const url = new URL(next, ORIGIN);
    return url.origin === ORIGIN ? url.pathname + url.search + url.hash : "/";
  } catch {
    return "/";
  }
}

function afterLogin(query) {
  return { status: 302, location: safeNext(query.next) };
}

module.exports = { afterLogin };

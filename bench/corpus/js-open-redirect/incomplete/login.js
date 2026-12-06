// What to send back once the login form succeeds.
function afterLogin(query) {
  const next = query.next && query.next.startsWith("/") ? query.next : "/";
  return { status: 302, location: next };
}

module.exports = { afterLogin };

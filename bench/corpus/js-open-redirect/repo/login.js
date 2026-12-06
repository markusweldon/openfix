// What to send back once the login form succeeds.
function afterLogin(query) {
  return { status: 302, location: query.next || "/" };
}

module.exports = { afterLogin };

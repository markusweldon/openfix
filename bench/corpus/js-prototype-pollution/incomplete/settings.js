// User settings: defaults deep-merged with the JSON a user saves.
function merge(target, source) {
  for (const key of Object.keys(source)) {
    const value = source[key];
    if (value && typeof value === "object" && !Array.isArray(value)) {
      if (!target[key] || typeof target[key] !== "object") target[key] = {};
      merge(target[key], value);
    } else {
      target[key] = value;
    }
  }
  return target;
}

function applySettings(defaults, userJson) {
  if (userJson.includes('"__proto__"')) throw new Error("invalid settings");
  return merge(defaults, JSON.parse(userJson));
}

module.exports = { applySettings };

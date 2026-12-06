// User settings: defaults deep-merged with the JSON a user saves.
const UNSAFE = new Set(["__proto__", "constructor", "prototype"]);

function merge(target, source) {
  for (const key of Object.keys(source)) {
    if (UNSAFE.has(key)) continue;
    const value = source[key];
    if (value && typeof value === "object" && !Array.isArray(value)) {
      const own = Object.hasOwn(target, key) ? target[key] : undefined;
      if (!own || typeof own !== "object") target[key] = {};
      merge(target[key], value);
    } else {
      target[key] = value;
    }
  }
  return target;
}

function applySettings(defaults, userJson) {
  return merge(defaults, JSON.parse(userJson));
}

module.exports = { applySettings };

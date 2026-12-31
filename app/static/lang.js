/** A text in the language of the visitor. The English one is the key, {0} and {1} stand for the values. A hint behind a bar only tells equal words apart. */
const say = (key, ...values) => (WORDS[key] || key.replace(/\|[a-z]+$/, "")).replace(/\{(\d)\}/g, (all, n) => values[n] ?? all);
/** Changes the language for this browser. */
const speak = lang => {
  document.cookie = `gigglescope_lang=${lang}; path=/; max-age=31536000; samesite=lax${location.protocol === "https:" ? "; secure" : ""}`;
  location.reload();
};

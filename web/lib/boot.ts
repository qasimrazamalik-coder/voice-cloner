/** Runs first in <head>, before any stylesheet, font or API request: moves a `#api=…&key=…` connect fragment into memory and wipes it
 *  from the address bar and history (lib/api.ts stores it), so the key never sits in the URL while anything else loads. */
export const CONNECT_BOOT = `try{var h=location.hash;if(h.indexOf("api=")>-1){window.__vcConnect=h.slice(1);history.replaceState(history.state,"",location.pathname+location.search)}}catch(e){}`;

/** Runs before React so the page is laid out in the right direction from the first paint. Lives here, not in the "use client"
 *  i18n module: a string imported from a client module into the server layout arrives as a client reference, not the string.
 *  Must use the same storage key as lib/i18n.tsx. */
export const LANG_BOOT = `try{var l=new URLSearchParams(location.search).get("lang")||localStorage.getItem("voice-cloner.lang");if(l==="ur"){document.documentElement.lang="ur";document.documentElement.dir="rtl"}}catch(e){}`;

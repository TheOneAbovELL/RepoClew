/** Runs before the first paint, so the page never flashes in the wrong colours. */
export const THEME_KEY = "cs-theme";
export const THEME_SCRIPT = `try{var t=localStorage.getItem("${THEME_KEY}")||"dark";document.documentElement.dataset.theme=t==="system"?(matchMedia("(prefers-color-scheme: light)").matches?"light":"dark"):t}catch(e){}`;

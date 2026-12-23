// "Use where I am now": fills the church form's position from this device.
// Only on our own admin pages (the page's rules allow no other script).
"use strict";

for (const button of document.querySelectorAll("[data-locate]")) {
  const form = button.closest("form");
  const status = form.querySelector("[data-locate-status]");
  if (!("geolocation" in navigator)) continue;
  button.hidden = false;
  button.addEventListener("click", () => {
    status.textContent = "Finding where you are…";
    button.disabled = true;
    navigator.geolocation.getCurrentPosition(
      (place) => {
        button.disabled = false;
        const { latitude, longitude, accuracy } = place.coords;
        form.elements.latitude.value = latitude.toFixed(6);
        form.elements.longitude.value = longitude.toFixed(6);
        const metres = Math.round(accuracy);
        status.textContent = metres <= 30
          ? `Filled in: accurate to about ${metres} m. Check it on the map before saving.`
          : `Filled in, but only accurate to about ${metres} m: stand at the church with a phone, ` +
            "or copy the position from the map. Never save a guess.";
        status.classList.toggle("warn", metres > 30);
      },
      (error) => {
        button.disabled = false;
        status.textContent = error.code === error.PERMISSION_DENIED
          ? "The browser was not allowed to tell where you are. Allow location for this site, or copy the position from the map."
          : "Your position could not be found. Try again, or copy it from the map.";
        status.classList.add("warn");
      },
      { enableHighAccuracy: true, timeout: 20000, maximumAge: 0 },
    );
  });
}

// "Amharic → English" / "English → Amharic": fills the other language's name
// and area from the server's suggestion (usual church words and saints'
// names, other words letter by letter), for the admin to check before saving.
for (const button of document.querySelectorAll("[data-convert]")) {
  const form = button.closest("form");
  const box = button.closest("[data-convert-box]");
  const field = box.dataset.convertBox;
  const status = box.querySelector("[data-convert-status]");
  button.hidden = false;
  button.addEventListener("click", async () => {
    const to = button.dataset.convert;
    const from = to === "en" ? "am" : "en";
    const source = form.elements[`${field}_${from}`];
    const target = form.elements[`${field}_${to}`];
    status.classList.remove("warn");
    if (!source.value.trim()) {
      status.textContent = `Type the ${from === "am" ? "Amharic" : "English"} ${field} first.`;
      return;
    }
    if (target.value.trim() &&
        !window.confirm("Replace what is already typed in the other language?")) return;
    status.textContent = "Writing…";
    try {
      const query = new URLSearchParams({ text: source.value, to });
      const answer = await fetch(`/admin/churches/transliterate?${query}`, {
        headers: { Accept: "application/json" }, credentials: "same-origin",
      });
      if (!answer.ok) throw new Error(String(answer.status));
      target.value = (await answer.json()).text;
      status.textContent = "Filled in: a first draft. Check every word (and the spelling of places) before saving.";
      status.classList.add("warn");
    } catch {
      status.textContent = "It didn't work: sign in again, or type it yourself.";
      status.classList.add("warn");
    }
  });
}

// The eye: a "Show" button next to each password box, to check what was typed.
// The password is hidden again before the form is sent, so the browser never
// keeps it as plain text.
for (const input of document.querySelectorAll('input[type="password"]')) {
  const box = document.createElement("span");
  box.className = "password-box";
  input.replaceWith(box);
  const button = document.createElement("button");
  button.type = "button";
  button.className = "ghost show-password";
  button.textContent = "👁 Show";
  button.setAttribute("aria-label", "Show password");
  button.setAttribute("aria-pressed", "false");
  box.append(input, button);
  const hide = (hidden) => {
    input.type = hidden ? "password" : "text";
    button.textContent = hidden ? "👁 Show" : "🙈 Hide";
    button.setAttribute("aria-label", hidden ? "Show password" : "Hide password");
    button.setAttribute("aria-pressed", String(!hidden));
  };
  button.addEventListener("click", (event) => {
    event.preventDefault();  // inside a <label>: don't pass the click on
    hide(input.type === "text");
    input.focus();
  });
  input.form?.addEventListener("submit", () => hide(true));
}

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

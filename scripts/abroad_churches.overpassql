// Our churches anywhere in the world, from the OpenStreetMap search service (Overpass).
// Only places whose tag or name says Ethiopian/Eritrean Orthodox or Tewahedo, so the
// answer stays small. scripts/fetch_osm_churches.py then checks each one with the
// same strict rules as the map files (Ethiopia itself comes from its map file).
[out:json][timeout:600];
(
  nwr["amenity"="place_of_worship"]["denomination"~"ethiopian|eritrean|tewah|eotc",i];
  nwr["amenity"="place_of_worship"]["name"~"ethiopi|eritre|tewah|tawah|ተዋሕዶ|ተዋህዶ|ኦርቶዶክስ|äthiopi|éthiopi|etiop|érythr",i];
  nwr["amenity"="place_of_worship"]["name:en"~"ethiopi|eritre|tewah|tawah",i];
  nwr["amenity"="place_of_worship"]["name:am"];
);
out center tags;

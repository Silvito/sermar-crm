// Interacciones mínimas: menú en celular, cerrar resultados rápidos y confirmaciones.
(function () {
  var menu = document.getElementById("menu"), lateral = document.getElementById("lateral");
  if (menu && lateral) menu.addEventListener("click", function () { lateral.classList.toggle("abierto"); });
  var rapida = document.getElementById("rapida");
  document.addEventListener("click", function (e) {
    if (rapida && !e.target.closest(".buscador")) rapida.innerHTML = "";
  });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && rapida) rapida.innerHTML = ""; });
  // Formularios con data-cuidar: si tienen cambios y se envía OTRO formulario o se sigue un enlace, se avisa antes.
  var SIN_GUARDAR = "Hay cambios en «Trabajo» que todavía no guardó: si sigue, ";
  function cambio(c) {
    if (c.tagName !== "SELECT") return c.value !== c.defaultValue;
    var inicial = Array.prototype.findIndex.call(c.options, function (o) { return o.defaultSelected; });
    return c.selectedIndex !== Math.max(inicial, 0);
  }
  function hayTextoSinGuardar(enviado) {
    return Array.prototype.some.call(document.querySelectorAll("form[data-cuidar]"), function (f) {
      return f !== enviado && Array.prototype.some.call(f.querySelectorAll("textarea, select"), cambio);
    });
  }
  document.addEventListener("click", function (e) {
    var enlace = e.target.closest("a[href]");
    if (!enlace || !hayTextoSinGuardar(null)) return;
    var que = enlace.target === "_blank" ? "no van a aparecer ahí." : "se pierden.";
    if (!window.confirm(SIN_GUARDAR + que + " ¿Seguir igual?")) e.preventDefault();
  });
  document.addEventListener("submit", function (e) {
    // La pregunta puede estar en el formulario o en el botón apretado (e.submitter; con Enter, el botón principal).
    var msg = e.target.getAttribute("data-confirmar") || (e.submitter && e.submitter.getAttribute("data-confirmar"));
    if (hayTextoSinGuardar(e.target)) msg = SIN_GUARDAR + "se pierden." + (msg ? "\n\n" + msg : " ¿Seguir igual?");
    if (msg && !window.confirm(msg)) e.preventDefault();
  });
})();
document.addEventListener("click", function (e) {
  if (e.target.closest("[data-imprimir]")) window.print();
});
// Campo que se muestra solo con cierta opción elegida (p. ej. «Otro» en la recepción digital).
// Sin JavaScript el campo queda siempre visible; el servidor valida igual.
(function () {
  var cajas = document.querySelectorAll("[data-mostrar-si]");
  Array.prototype.forEach.call(cajas, function (caja) {
    var form = caja.closest("form");
    var control = form && form.querySelector('[name="' + caja.getAttribute("data-mostrar-si") + '"]');
    if (!control) return;
    var actualizar = function () { caja.hidden = control.value !== caja.getAttribute("data-valor"); };
    control.addEventListener("change", actualizar);
    actualizar();
  });
})();

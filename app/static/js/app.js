// Interacciones mínimas: menú en celular, cerrar resultados rápidos y confirmaciones.
(function () {
  var menu = document.getElementById("menu"), lateral = document.getElementById("lateral");
  if (menu && lateral) menu.addEventListener("click", function () { lateral.classList.toggle("abierto"); });
  var rapida = document.getElementById("rapida");
  document.addEventListener("click", function (e) {
    if (rapida && !e.target.closest(".buscador")) rapida.innerHTML = "";
  });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && rapida) rapida.innerHTML = ""; });
  document.addEventListener("submit", function (e) {
    var msg = e.target.getAttribute("data-confirmar");
    if (msg && !window.confirm(msg)) e.preventDefault();
  });
})();
document.addEventListener("click", function (e) {
  if (e.target.closest("[data-imprimir]")) window.print();
});

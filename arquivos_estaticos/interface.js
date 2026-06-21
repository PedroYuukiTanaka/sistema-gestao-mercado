document.addEventListener("DOMContentLoaded", function () {
  var appModal = document.getElementById("appModal");
  var appModalTitle = document.getElementById("appModalTitle");
  var appModalMessage = document.getElementById("appModalMessage");
  var appModalClose = document.getElementById("appModalClose");
  var flashModalData = document.getElementById("flashModalData");
  var autoCloseTimeout = null;

  function abrirPopupApp(titulo, mensagem, tempoMs) {
    if (!appModal || !appModalTitle || !appModalMessage || !appModalClose) {
      return;
    }
    
    // Limpa timeout anterior se existir
    if (autoCloseTimeout) {
      clearTimeout(autoCloseTimeout);
    }
    
    appModalTitle.textContent = titulo || "Atualização";
    appModalMessage.textContent = mensagem || "Ação concluída.";
    appModal.classList.remove("hidden");
    appModalClose.focus();
    
    // Define tempo padrão de 4 segundos se não for especificado
    var tempo = tempoMs || 4000;
    autoCloseTimeout = setTimeout(function() {
      fecharPopupApp();
    }, tempo);
  }

  function fecharPopupApp() {
    if (autoCloseTimeout) {
      clearTimeout(autoCloseTimeout);
    }
    if (appModal) {
      appModal.classList.add("hidden");
    }
  }

  window.abrirPopupApp = abrirPopupApp;
  window.fecharPopupApp = fecharPopupApp;

  if (appModalClose) {
    appModalClose.addEventListener("click", fecharPopupApp);
  }
  if (appModal) {
    appModal.addEventListener("click", function (evento) {
      if (evento.target === appModal) {
        fecharPopupApp();
      }
    });
    // Cancela o auto-close se o usuário interagir com a modal
    appModal.addEventListener("mouseenter", function() {
      if (autoCloseTimeout) {
        clearTimeout(autoCloseTimeout);
        autoCloseTimeout = null;
      }
    });
  }
  document.addEventListener("keydown", function (evento) {
    if (evento.key === "Escape" && appModal && !appModal.classList.contains("hidden")) {
      fecharPopupApp();
    }
  });
  if (flashModalData) {
    abrirPopupApp(flashModalData.dataset.title, flashModalData.dataset.message);
  }

  var drawer = document.getElementById("notifDrawer");
  var backdrop = document.getElementById("drawerBackdrop");
  var btnNotif = document.getElementById("btnNotif");
  var closeNotif = document.getElementById("closeNotif");

  function openDrawer() {
    if (!drawer || !backdrop) {
      return;
    }
    drawer.classList.add("open");
    backdrop.classList.remove("hidden");
  }

  function closeDrawer() {
    if (!drawer || !backdrop) {
      return;
    }
    drawer.classList.remove("open");
    backdrop.classList.add("hidden");
  }

  if (btnNotif) {
    btnNotif.addEventListener("click", openDrawer);
  }
  if (closeNotif) {
    closeNotif.addEventListener("click", closeDrawer);
  }
  if (backdrop) {
    backdrop.addEventListener("click", closeDrawer);
  }

  var filtroNome = document.getElementById("filtroProdNome");
  var filtroCategoria = document.getElementById("filtroProdCategoria");
  var filtroPerecivel = document.getElementById("filtroProdPerecivel");
  var filtroStatus = document.getElementById("filtroProdStatus");
  var limparFiltros = document.getElementById("btnLimparFiltrosProd");
  var produtosBody = document.getElementById("produtosBody");
  var vazio = document.getElementById("produtosFiltroVazio");

  function filtrarProdutos() {
    if (!produtosBody) {
      return;
    }

    var busca = (filtroNome && filtroNome.value || "").toLowerCase().trim();
    var categoria = filtroCategoria && filtroCategoria.value || "";
    var perecivel = filtroPerecivel && filtroPerecivel.value || "";
    var status = filtroStatus && filtroStatus.value || "";
    var visiveis = 0;

    produtosBody.querySelectorAll("tr[data-nome]").forEach(function (linha) {
      var texto = (linha.dataset.nome || "") + " " + (linha.dataset.codigo || "");
      var okBusca = !busca || texto.indexOf(busca) !== -1;
      var okCategoria = !categoria || linha.dataset.categoria === categoria;
      var okPerecivel = !perecivel || linha.dataset.perecivel === perecivel;
      var okStatus = !status || linha.dataset.status === status;
      var mostrar = okBusca && okCategoria && okPerecivel && okStatus;
      linha.classList.toggle("hidden", !mostrar);
      if (mostrar) {
        visiveis += 1;
      }
    });

    if (vazio) {
      vazio.classList.toggle("hidden", visiveis !== 0);
    }
  }

  window.filtrarProdutosEstoque = filtrarProdutos;

  [filtroNome, filtroCategoria, filtroPerecivel, filtroStatus].forEach(function (el) {
    if (el) {
      el.addEventListener("input", filtrarProdutos);
      el.addEventListener("change", filtrarProdutos);
    }
  });

  if (limparFiltros) {
    limparFiltros.addEventListener("click", function () {
      if (filtroNome) {
        filtroNome.value = "";
      }
      if (filtroCategoria) {
        filtroCategoria.value = "";
      }
      if (filtroPerecivel) {
        filtroPerecivel.value = "";
      }
      if (filtroStatus) {
        filtroStatus.value = "";
      }
      filtrarProdutos();
    });
  }
});

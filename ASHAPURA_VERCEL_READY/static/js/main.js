/**
 * ============================================================================
 * ASHAPURA JEWELS - MAIN JAVASCRIPT (main.js)
 * ============================================================================
 * Description: Handles UI interactions, mobile navigation drawers,
 *              password visibility toggles, and live image previews.
 * ============================================================================
 */

(function () {
  "use strict";

  // --------------------------------------------------------------------------
  // 1. Customer Storefront Mobile Navigation Drawer
  // --------------------------------------------------------------------------
  function setupStoreMobileDrawer() {
    const menuBtn = document.getElementById("mobile-menu-toggle");
    const drawerClose = document.getElementById("drawer-close");
    const drawer = document.getElementById("mobile-drawer");
    const backdrop = document.getElementById("drawer-backdrop");

    if (!menuBtn || !drawer) return;

    function openDrawer() {
      drawer.classList.add("open");
      if (backdrop) backdrop.classList.add("active");
      document.body.style.overflow = "hidden";
    }

    function closeDrawer() {
      drawer.classList.remove("open");
      if (backdrop) backdrop.classList.remove("active");
      document.body.style.overflow = "";
    }

    menuBtn.addEventListener("click", openDrawer);
    if (drawerClose) drawerClose.addEventListener("click", closeDrawer);
    if (backdrop) backdrop.addEventListener("click", closeDrawer);

    document.querySelectorAll(".mobile-nav-link").forEach(function (link) {
      link.addEventListener("click", closeDrawer);
    });
  }

  // --------------------------------------------------------------------------
  // 2. Admin Panel Mobile Sidebar Drawer
  // --------------------------------------------------------------------------
  function setupAdminMobileDrawer() {
    const adminMenuBtn = document.getElementById("admin-menu-toggle");
    const adminCloseBtn = document.getElementById("admin-sidebar-close");
    const adminSidebar = document.getElementById("admin-sidebar");
    const adminBackdrop = document.getElementById("admin-backdrop");

    if (!adminMenuBtn || !adminSidebar) return;

    function openAdminSidebar() {
      adminSidebar.classList.add("open");
      if (adminBackdrop) adminBackdrop.classList.add("active");
      document.body.style.overflow = "hidden";
    }

    function closeAdminSidebar() {
      adminSidebar.classList.remove("open");
      if (adminBackdrop) adminBackdrop.classList.remove("active");
      document.body.style.overflow = "";
    }

    adminMenuBtn.addEventListener("click", openAdminSidebar);
    if (adminCloseBtn) adminCloseBtn.addEventListener("click", closeAdminSidebar);
    if (adminBackdrop) adminBackdrop.addEventListener("click", closeAdminSidebar);
  }

  // --------------------------------------------------------------------------
  // 3. Password Visibility Toggles
  // --------------------------------------------------------------------------
  function setupPasswordToggles() {
    document.querySelectorAll(".pw-toggle-btn, .pw-toggle").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const wrapper = btn.closest(".pw-wrapper");
        if (!wrapper) return;
        const input = wrapper.querySelector("input");
        if (!input) return;

        if (input.type === "password") {
          input.type = "text";
          btn.textContent = "🔒";
          btn.title = "Hide password";
        } else {
          input.type = "password";
          btn.textContent = "👁";
          btn.title = "Show password";
        }
      });
    });
  }

  // --------------------------------------------------------------------------
  // 4. Auto-Dismiss Flash Alerts
  // --------------------------------------------------------------------------
  function setupFlashAlerts() {
    setTimeout(function () {
      document.querySelectorAll(".admin-flash").forEach(function (alertBox) {
        alertBox.style.transition = "opacity 0.4s ease";
        alertBox.style.opacity = "0";
        setTimeout(function () {
          alertBox.remove();
        }, 400);
      });
    }, 6000);
  }

  // --------------------------------------------------------------------------
  // 5. Initialize All Handlers on DOM Ready
  // --------------------------------------------------------------------------
  document.addEventListener("DOMContentLoaded", function () {
    setupStoreMobileDrawer();
    setupAdminMobileDrawer();
    setupPasswordToggles();
    setupFlashAlerts();
  });
})();

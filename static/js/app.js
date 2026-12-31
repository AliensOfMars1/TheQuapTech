"use strict";

/* After a form-submit redirect to /#contact, snap there instantly
   instead of smooth-scrolling. Nav-link clicks stay smooth. */
if (window.location.hash) {
  const hashTarget = document.querySelector(window.location.hash);
  if (hashTarget) {
    document.documentElement.style.scrollBehavior = "auto";
    hashTarget.scrollIntoView({ block: "start" });
    requestAnimationFrame(() => {
      document.documentElement.style.scrollBehavior = "";
    });
  }
}

const toggle = (element) => element && element.classList.toggle("active");

const header = document.querySelector("[data-header]");
const goTopBtn = document.querySelector("[data-go-top]");
const updateScrollState = () => {
  const scrolled = window.scrollY >= 10;
  header?.classList.toggle("active", scrolled);
  goTopBtn?.classList.toggle("active", scrolled);
};
window.addEventListener("scroll", updateScrollState, { passive: true });
updateScrollState();

const navToggleBtn = document.querySelector("[data-nav-toggle-btn]");
const navbar = document.querySelector("[data-navbar]");
navToggleBtn?.addEventListener("click", () => {
  toggle(navToggleBtn); toggle(navbar); toggle(document.body);
});
navbar?.querySelectorAll("a").forEach(link => link.addEventListener("click", () => {
  navToggleBtn?.classList.remove("active");
  navbar.classList.remove("active");
  document.body.classList.remove("active");
}));

const toggleBtnBox = document.querySelector("[data-toggle-box]");
const toggleBtns = document.querySelectorAll("[data-toggle-btn]");
const skillsBox = document.querySelector("[data-skills-box]");
toggleBtns.forEach((button, index) => button.addEventListener("click", () => {
  toggleBtnBox?.classList.toggle("active", index === 1);
  toggleBtns.forEach((item, i) => item.classList.toggle("active", i === index));
  skillsBox?.classList.toggle("active", index === 1);
}));

const themeToggleBtn = document.querySelector("[data-theme-btn]");
const applyTheme = (theme) => {
  document.body.classList.toggle("light-theme", theme === "light-theme");
  document.body.classList.toggle("dark-theme", theme !== "light-theme");
  themeToggleBtn?.classList.toggle("active", theme === "light-theme");
};
const savedTheme = localStorage.getItem("theme") || "light-theme";
applyTheme(savedTheme);
themeToggleBtn?.addEventListener("click", () => {
  const nextTheme = document.body.classList.contains("dark-theme") ? "light-theme" : "dark-theme";
  applyTheme(nextTheme);
  localStorage.setItem("theme", nextTheme);
});

const year = document.getElementById("year");
if (year) year.textContent = new Date().getFullYear();

/* Anti-bot: record when the form was rendered */
const formTs = document.getElementById("form_ts");
if (formTs) formTs.value = Date.now();
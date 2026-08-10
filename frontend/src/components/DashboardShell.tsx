"use client";

import React, { useState, useEffect } from "react";
import {
  LayoutDashboard,
  FolderKanban,
  LineChart,
  FileSpreadsheet,
  FileText,
  Settings as SettingsIcon,
  Search,
  Bell,
  Sun,
  Moon,
  Menu,
  X,
  ChevronLeft,
  ChevronRight,
  User,
  LogOut,
  Sparkles,
  ShieldCheck,
  BrainCircuit,
} from "lucide-react";
import { motion, AnimatePresence } from "framer-motion";

export type NavItemType =
  | "dashboard"
  | "projects"
  | "analytics"
  | "swarm"
  | "reports"
  | "files"
  | "settings";

interface DashboardShellProps {
  activeItem: NavItemType;
  onNavItemClick: (item: NavItemType) => void;
  uploadedFilename: string | null;
  onCloseDataset?: () => void;
  children: React.ReactNode;
}

export default function DashboardShell({
  activeItem,
  onNavItemClick,
  uploadedFilename,
  onCloseDataset,
  children,
}: DashboardShellProps) {
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState(false);
  const [isMobileMenuOpen, setIsMobileMenuOpen] = useState(false);
  const [isProfileDropdownOpen, setIsProfileDropdownOpen] = useState(false);
  const [isNotificationsOpen, setIsNotificationsOpen] = useState(false);
  const [isDarkMode, setIsDarkMode] = useState(false);

  // Load and apply theme
  useEffect(() => {
    const savedTheme = localStorage.getItem("theme");
    const isDark = savedTheme === "dark";
    setIsDarkMode(isDark);
    if (isDark) {
      document.documentElement.classList.add("theme-dark");
    } else {
      document.documentElement.classList.remove("theme-dark");
    }
  }, []);

  const toggleTheme = () => {
    const newDarkState = !isDarkMode;
    setIsDarkMode(newDarkState);
    if (newDarkState) {
      document.documentElement.classList.add("theme-dark");
      localStorage.setItem("theme", "dark");
    } else {
      document.documentElement.classList.remove("theme-dark");
      localStorage.setItem("theme", "light");
    }
  };

  const navItems = [
    {
      id: "dashboard" as NavItemType,
      label: "Dashboard",
      icon: LayoutDashboard,
    },
    { id: "projects" as NavItemType, label: "Projects", icon: FolderKanban },
    {
      id: "analytics" as NavItemType,
      label: "Analytics",
      icon: LineChart,
      requiresFile: true,
    },
    { id: "swarm" as NavItemType, label: "Swarm AI", icon: BrainCircuit },
    {
      id: "reports" as NavItemType,
      label: "Reports",
      icon: FileText,
      requiresFile: true,
    },
    {
      id: "files" as NavItemType,
      label: "Files",
      icon: FileSpreadsheet,
      requiresFile: true,
    },
    { id: "settings" as NavItemType, label: "Settings", icon: SettingsIcon },
  ];

  // Get display label for breadcrumbs
  const getBreadcrumbLabel = (id: string) => {
    if (id === "dashboard") return "Overview";
    return id.charAt(0).toUpperCase() + id.slice(1);
  };

  const activeNavItem = navItems.find((item) => item.id === activeItem);

  return (
    <div className="min-h-screen flex bg-neutral-50 text-zinc-900 theme-dark:bg-[#09090b] theme-dark:text-zinc-100 transition-colors duration-300 font-body antialiased">
      {/* Mobile Drawer Menu Overlay */}
      <AnimatePresence>
        {isMobileMenuOpen && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={() => setIsMobileMenuOpen(false)}
            className="fixed inset-0 bg-black/40 z-40 lg:hidden backdrop-blur-sm"
          />
        )}
      </AnimatePresence>

      {/* LEFT SIDEBAR */}
      <aside
        className={`fixed top-0 bottom-0 left-0 z-50 flex flex-col p-4 bg-white text-zinc-900 theme-dark:bg-[#141416] transition-all duration-300 ease-in-out
          ${isSidebarCollapsed ? "w-20" : "w-64"}
          ${isMobileMenuOpen ? "translate-x-0" : "-translate-x-full lg:translate-x-0"}
          lg:relative lg:translate-x-0 m-3 rounded-xl border border-zinc-200 theme-dark:border-zinc-800 shadow-sm`}
      >
        {/* Sidebar Header */}
        <div className="flex items-center justify-between mb-8 px-2 py-1">
          <div className="flex items-center gap-3 overflow-hidden">
            <div className="flex items-center justify-center w-9 h-9 rounded-lg bg-zinc-100 text-zinc-900 theme-dark:bg-zinc-850 theme-dark:text-zinc-100 border border-zinc-200 theme-dark:border-zinc-800">
              <BrainCircuit className="w-5 h-5 text-blue-600 theme-dark:text-blue-400" />
            </div>
            {!isSidebarCollapsed && (
              <motion.div
                initial={{ opacity: 0, x: -10 }}
                animate={{ opacity: 1, x: 0 }}
                className="flex flex-col"
              >
                <span className="font-display font-semibold text-sm tracking-tight text-zinc-900 theme-dark:text-white">
                  Lumiq
                </span>
                <span className="text-[10px] text-zinc-400 theme-dark:text-zinc-500 font-medium">
                  Data Workspace
                </span>
              </motion.div>
            )}
          </div>

          {/* Collapse/Expand Toggle button (Desktop) */}
          <button
            onClick={() => setIsSidebarCollapsed(!isSidebarCollapsed)}
            className="hidden lg:flex items-center justify-center w-6 h-6 rounded-lg bg-zinc-50 border border-zinc-200 text-zinc-500 hover:text-zinc-900 hover:bg-zinc-100 theme-dark:bg-zinc-800 theme-dark:border-zinc-700 theme-dark:text-zinc-400 theme-dark:hover:text-white theme-dark:hover:bg-zinc-700 transition-colors"
          >
            {isSidebarCollapsed ? (
              <ChevronRight size={14} />
            ) : (
              <ChevronLeft size={14} />
            )}
          </button>

          {/* Close button (Mobile) */}
          <button
            onClick={() => setIsMobileMenuOpen(false)}
            className="lg:hidden p-1 rounded-lg text-zinc-500 hover:bg-zinc-100 theme-dark:text-zinc-400 theme-dark:hover:bg-zinc-800"
          >
            <X size={18} />
          </button>
        </div>

        {/* Sidebar Navigation */}
        <nav className="flex-1 space-y-1 px-1 overflow-y-auto">
          {navItems.map((item) => {
            const Icon = item.icon;
            const isActive = activeItem === item.id;
            const isDisabled = item.requiresFile && !uploadedFilename;

            return (
              <button
                key={item.id}
                onClick={() => {
                  if (!isDisabled) {
                    onNavItemClick(item.id);
                    setIsMobileMenuOpen(false);
                  }
                }}
                disabled={isDisabled}
                className={`w-full flex items-center gap-3.5 px-3 py-2.5 rounded-lg text-xs font-semibold tracking-wide transition-all duration-200 relative group
                  ${
                    isActive
                      ? "bg-zinc-100 text-zinc-900 theme-dark:bg-zinc-800/60 theme-dark:text-white font-bold"
                      : isDisabled
                        ? "opacity-35 cursor-not-allowed text-zinc-400"
                        : "text-zinc-500 hover:bg-zinc-50 hover:text-zinc-900 theme-dark:text-zinc-400 theme-dark:hover:bg-zinc-800/40 theme-dark:hover:text-white"
                  }`}
              >
                {/* Active Indicator Line */}
                {isActive && (
                  <motion.div
                    layoutId="active-indicator"
                    className="absolute left-0 top-2 bottom-2 w-1 bg-blue-600 theme-dark:bg-blue-400 rounded-r-md"
                  />
                )}

                <Icon
                  size={16}
                  className={`shrink-0 ${isActive ? "text-blue-600 theme-dark:text-blue-400" : "text-zinc-400 group-hover:text-zinc-900 theme-dark:group-hover:text-white"}`}
                />

                {!isSidebarCollapsed && (
                  <span className="truncate flex-1 text-left">
                    {item.label}
                  </span>
                )}

                {/* Lock badge for inactive csv actions */}
                {isDisabled && !isSidebarCollapsed && (
                  <span className="text-[9px] px-2 py-0.5 rounded bg-zinc-100 text-zinc-500 border border-zinc-200 uppercase tracking-widest scale-90 theme-dark:bg-zinc-800 theme-dark:text-zinc-400 theme-dark:border-zinc-700">
                    Lock
                  </span>
                )}

                {/* Tooltip for collapsed states */}
                {isSidebarCollapsed && (
                  <div className="absolute left-20 bg-zinc-900 text-white text-[11px] font-bold px-2.5 py-1.5 rounded-lg border border-zinc-800 shadow-md opacity-0 scale-90 group-hover:opacity-100 group-hover:scale-100 pointer-events-none transition-all duration-150 z-50 whitespace-nowrap theme-dark:bg-zinc-950 theme-dark:border-zinc-800">
                    {item.label} {isDisabled ? "(Upload CSV first)" : ""}
                  </div>
                )}
              </button>
            );
          })}
        </nav>

        {/* User Profile Section at Bottom */}
        <div className="mt-auto border-t border-zinc-200 theme-dark:border-zinc-800 pt-4 px-1">
          <div className="relative">
            <button
              onClick={() => setIsProfileDropdownOpen(!isProfileDropdownOpen)}
              className="w-full flex items-center gap-3 p-2 rounded-lg hover:bg-zinc-50 theme-dark:hover:bg-zinc-800/40 transition-colors text-left"
            >
              <div className="w-9 h-9 rounded-full bg-zinc-150 text-zinc-700 theme-dark:bg-zinc-800 theme-dark:text-zinc-300 flex items-center justify-center text-xs font-bold border border-zinc-200 theme-dark:border-zinc-700 shadow-inner">
                US
              </div>
              {!isSidebarCollapsed && (
                <div className="flex-1 min-w-0">
                  <p className="text-xs font-semibold text-zinc-900 theme-dark:text-white truncate">
                    User Session
                  </p>
                  <p className="text-[10px] text-zinc-400 theme-dark:text-zinc-500 truncate">
                    analyst@lumiq.ai
                  </p>
                </div>
              )}
            </button>

            {/* Profile Dropdown */}
            {isProfileDropdownOpen && (
              <div className="absolute bottom-full left-0 mb-2 w-full min-w-[200px] bg-white border border-zinc-200 rounded-xl shadow-lg p-2 z-50 theme-dark:bg-[#141416] theme-dark:border-zinc-800 animate-in fade-in slide-in-from-bottom-2">
                <div className="px-3 py-2 border-b border-zinc-200 theme-dark:border-zinc-800 text-zinc-500">
                  <p className="text-[9px] uppercase font-bold tracking-widest text-zinc-400">
                    Active Workspace
                  </p>
                  <p className="text-xs font-semibold text-zinc-850 theme-dark:text-white mt-0.5 truncate">
                    {uploadedFilename ? uploadedFilename : "Local Sandbox"}
                  </p>
                </div>
                <button
                  onClick={() => {
                    setIsProfileDropdownOpen(false);
                    onNavItemClick("settings");
                  }}
                  className="w-full text-left px-3 py-2 text-xs text-zinc-700 hover:bg-zinc-50 rounded-lg flex items-center gap-2 mt-1 font-semibold theme-dark:text-white theme-dark:hover:bg-zinc-800/60"
                >
                  <User size={13} className="text-zinc-400" />
                  View Account
                </button>
                {uploadedFilename && onCloseDataset && (
                  <button
                    onClick={() => {
                      setIsProfileDropdownOpen(false);
                      onCloseDataset();
                    }}
                    className="w-full text-left px-3 py-2 text-xs text-red-650 hover:bg-red-50 rounded-lg flex items-center gap-2 font-semibold theme-dark:text-red-400 theme-dark:hover:bg-red-950/20"
                  >
                    <LogOut size={13} />
                    Unload CSV
                  </button>
                )}
              </div>
            )}
          </div>
        </div>
      </aside>

      {/* RIGHT WORKSPACE WRAPPER */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* STICKY TOP NAVIGATION */}
        <header className="sticky top-0 z-30 flex items-center justify-between px-6 py-4 bg-white border-b border-zinc-200 theme-dark:bg-[#141416]/85 theme-dark:border-zinc-800 backdrop-blur-xl">
          {/* Left: Breadcrumbs & Mobile Menu trigger */}
          <div className="flex items-center gap-4">
            <button
              onClick={() => setIsMobileMenuOpen(true)}
              className="lg:hidden p-2 rounded-lg bg-zinc-100 text-zinc-700 hover:bg-zinc-200 theme-dark:bg-zinc-800 theme-dark:text-zinc-200"
            >
              <Menu size={18} />
            </button>

            {/* Breadcrumb Navigation */}
            <nav className="hidden sm:flex items-center gap-2 text-xs font-semibold text-zinc-500 theme-dark:text-zinc-400">
              <span className="hover:text-zinc-900 transition-colors">
                Lumiq
              </span>
              <span>/</span>
              {uploadedFilename && (
                <>
                  <span className="hover:text-zinc-900 max-w-[120px] truncate text-zinc-700 theme-dark:text-zinc-300">
                    {uploadedFilename}
                  </span>
                  <span>/</span>
                </>
              )}
              <span className="text-zinc-900 font-bold theme-dark:text-white">
                {activeNavItem
                  ? getBreadcrumbLabel(activeNavItem.id)
                  : "Overview"}
              </span>
            </nav>
          </div>

          {/* Right: Search, Actions, Notifications, Theme toggle */}
          <div className="flex items-center gap-4">
            {/* Search Bar */}
            <div className="relative hidden md:block">
              <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none">
                <Search size={14} className="text-zinc-400" />
              </div>
              <input
                type="text"
                placeholder="Search csv tables, reports..."
                className="w-64 pl-10 pr-4 py-2 text-xs font-medium bg-zinc-100 hover:bg-zinc-150 focus:bg-white text-zinc-900 placeholder-zinc-400 rounded-lg border-0 focus:ring-2 focus:ring-blue-600/25 dark:focus:ring-blue-400/25 transition-all duration-200 theme-dark:bg-zinc-800/50 theme-dark:text-zinc-100 theme-dark:focus:bg-zinc-800"
              />
            </div>

            {/* Notification alert Bell */}
            <div className="relative">
              <button
                onClick={() => setIsNotificationsOpen(!isNotificationsOpen)}
                className="p-2.5 rounded-lg bg-zinc-100 text-zinc-750 hover:bg-zinc-200 theme-dark:bg-zinc-800/50 theme-dark:text-zinc-200 transition-colors relative"
              >
                <Bell size={15} />
                <span className="absolute top-1.5 right-1.5 w-2 h-2 rounded-full bg-blue-600 theme-dark:bg-blue-400 ring-2 ring-white theme-dark:ring-[#09090b]" />
              </button>

              {/* Notification Popover Panel */}
              {isNotificationsOpen && (
                <div className="absolute right-0 mt-3 w-80 bg-white border border-zinc-200 rounded-xl shadow-md p-4 z-50 theme-dark:bg-[#141416] theme-dark:border-zinc-800 animate-in fade-in slide-in-from-top-2">
                  <div className="flex justify-between items-center pb-2 border-b border-zinc-100 theme-dark:border-zinc-800">
                    <span className="text-xs font-bold text-zinc-900 theme-dark:text-white">
                      Recent Updates
                    </span>
                    <button
                      onClick={() => setIsNotificationsOpen(false)}
                      className="text-[10px] font-bold text-blue-600 hover:underline theme-dark:text-blue-400"
                    >
                      Clear All
                    </button>
                  </div>
                  <div className="py-3 space-y-3">
                    <div className="flex gap-3">
                      <div className="w-7 h-7 rounded-lg bg-zinc-100 theme-dark:bg-zinc-800 flex items-center justify-center shrink-0">
                        <ShieldCheck
                          size={14}
                          className="text-zinc-700 theme-dark:text-zinc-200"
                        />
                      </div>
                      <div>
                        <p className="text-xs font-semibold text-zinc-800 theme-dark:text-zinc-200">
                          Sandbox Ready
                        </p>
                        <p className="text-[10px] text-zinc-500 theme-dark:text-zinc-400 mt-0.5">
                          Secure AI code sandbox is online.
                        </p>
                      </div>
                    </div>
                  </div>
                </div>
              )}
            </div>

            {/* Theme Toggle */}
            <button
              onClick={toggleTheme}
              className="p-2.5 rounded-lg bg-zinc-100 text-zinc-700 hover:bg-zinc-200 theme-dark:bg-zinc-800/50 theme-dark:text-zinc-200 transition-colors"
              title="Toggle Theme"
            >
              {isDarkMode ? <Sun size={15} /> : <Moon size={15} />}
            </button>

            {/* Status Indicator */}
            <div className="hidden lg:flex items-center gap-2.5 pl-4 border-l border-zinc-200 theme-dark:border-zinc-800">
              <span className="relative flex h-2 w-2">
                <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-blue-400 opacity-75"></span>
                <span className="relative inline-flex rounded-full h-2 w-2 bg-blue-500"></span>
              </span>
              <span className="text-[10px] font-bold tracking-widest text-zinc-500 theme-dark:text-blue-400 uppercase">
                System Active
              </span>
            </div>
          </div>
        </header>

        {/* MAIN CONTENT AREA */}
        <main className="flex-1 p-6 md:p-8 overflow-y-auto max-w-7xl mx-auto w-full">
          {children}
        </main>
      </div>
    </div>
  );
}

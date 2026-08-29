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
  | "cleaning"
  | "analytics"
  | "projects"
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
    { id: "dashboard" as NavItemType, label: "Dashboard", icon: LayoutDashboard },
    { id: "cleaning" as NavItemType, label: "Data Cleaning", icon: Sparkles, requiresFile: true },
    { id: "analytics" as NavItemType, label: "Analytics", icon: LineChart, requiresFile: true },
    { id: "projects" as NavItemType, label: "Projects", icon: FolderKanban },
    { id: "swarm" as NavItemType, label: "Swarm AI", icon: BrainCircuit },
    { id: "reports" as NavItemType, label: "Reports", icon: FileText, requiresFile: true },
    { id: "files" as NavItemType, label: "Files", icon: FileSpreadsheet, requiresFile: true },
    { id: "settings" as NavItemType, label: "Settings", icon: SettingsIcon },
  ];

  // Get display label for breadcrumbs
  const getBreadcrumbLabel = (id: string) => {
    if (id === "dashboard") return "Overview";
    if (id === "cleaning") return "Data Cleaning";
    return id.charAt(0).toUpperCase() + id.slice(1);
  };

  const activeNavItem = navItems.find((item) => item.id === activeItem);

  return (
    <div className="min-h-screen flex bg-[#121411] text-[#e3e3dd] transition-colors duration-300 font-sans antialiased">
      
      {/* Mobile Drawer Menu Overlay */}
      <AnimatePresence>
        {isMobileMenuOpen && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={() => setIsMobileMenuOpen(false)}
            className="fixed inset-0 bg-black/60 z-40 lg:hidden backdrop-blur-sm"
          />
        )}
      </AnimatePresence>

      {/* LEFT SIDEBAR */}
      <aside
        className={`fixed top-0 bottom-0 left-0 z-50 flex flex-col p-4 bg-[#1a1c19] text-[#e3e3dd] transition-all duration-300 ease-in-out
          ${isSidebarCollapsed ? "w-20" : "w-64"}
          ${isMobileMenuOpen ? "translate-x-0" : "-translate-x-full lg:translate-x-0"}
          lg:relative lg:translate-x-0 m-3 rounded-2xl border border-[#43483f] shadow-sm`}
      >
        {/* Sidebar Header */}
        <div className="flex items-center justify-between mb-8 px-2 py-1">
          <div className="flex items-center gap-3 overflow-hidden">
            <div className="flex items-center justify-center w-9 h-9 rounded-xl bg-[#1e201d] text-[#e3e3dd] border border-[#43483f] overflow-hidden p-1 shrink-0">
              <img src="/lumiq-icon-light.png" alt="Lumiq Logo" className="w-7 h-7 object-contain" />
            </div>
            {!isSidebarCollapsed && (
              <motion.div
                initial={{ opacity: 0, x: -10 }}
                animate={{ opacity: 1, x: 0 }}
                className="flex flex-col"
              >
                <span className="font-sans font-semibold text-sm tracking-tight text-[#e3e3dd]">Lumiq</span>
                <span className="text-[10px] text-[#c3c8bc] font-medium">Data Workspace</span>
              </motion.div>
            )}
          </div>
          
          {/* Collapse/Expand Toggle button (Desktop) */}
          <button
            onClick={() => setIsSidebarCollapsed(!isSidebarCollapsed)}
            className="hidden lg:flex items-center justify-center w-6 h-6 rounded-full bg-[#1e201d] border border-[#43483f] text-[#c3c8bc] hover:text-[#e3e3dd] hover:bg-[#292a27] transition-colors"
          >
            {isSidebarCollapsed ? <ChevronRight size={14} /> : <ChevronLeft size={14} />}
          </button>

          {/* Close button (Mobile) */}
          <button
            onClick={() => setIsMobileMenuOpen(false)}
            className="lg:hidden p-1 rounded-full text-[#c3c8bc] hover:bg-[#292a27]"
          >
            <X size={18} />
          </button>
        </div>

        {/* Sidebar Navigation */}
        <nav className="flex-1 space-y-1.5 px-1 overflow-y-auto">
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
                className={`w-full flex items-center gap-3.5 px-3.5 py-2.5 rounded-full text-xs font-medium tracking-wide transition-all duration-200 relative group
                  ${isActive 
                    ? "bg-[#1e201d] text-[#e3e3dd] border border-[#43483f]/60 font-semibold shadow-sm" 
                    : isDisabled 
                      ? "opacity-35 cursor-not-allowed text-[#8d9287]" 
                      : "text-[#c3c8bc] hover:bg-[#292a27]/60 hover:text-[#e3e3dd]"
                  }`}
              >
                {/* Active Indicator Bar */}
                {isActive && (
                  <motion.div
                    layoutId="active-indicator"
                    className="absolute left-1 top-2 bottom-2 w-1 bg-[#9fbf8f] rounded-full"
                  />
                )}
                
                <Icon size={16} className={`shrink-0 ${isActive ? "text-[#9fbf8f]" : "text-[#8d9287] group-hover:text-[#e3e3dd]"}`} />
                
                {!isSidebarCollapsed && (
                  <span className="truncate flex-1 text-left">{item.label}</span>
                )}

                {/* Lock badge for inactive csv actions */}
                {isDisabled && !isSidebarCollapsed && (
                  <span className="text-[9px] px-2 py-0.5 rounded-full bg-[#121411] text-[#8d9287] border border-[#43483f] uppercase tracking-widest scale-90">
                    Lock
                  </span>
                )}

                {/* Tooltip for collapsed states */}
                {isSidebarCollapsed && (
                  <div className="absolute left-20 bg-[#121411] text-[#e3e3dd] text-[11px] font-bold px-2.5 py-1.5 rounded-xl border border-[#43483f] shadow-md opacity-0 scale-90 group-hover:opacity-100 group-hover:scale-100 pointer-events-none transition-all duration-150 z-50 whitespace-nowrap">
                    {item.label} {isDisabled ? "(Upload CSV first)" : ""}
                  </div>
                )}
              </button>
            );
          })}
        </nav>

        {/* User Profile Section at Bottom */}
        <div className="mt-auto border-t border-[#43483f] pt-4 px-1">
          <div className="relative">
            <button
              onClick={() => setIsProfileDropdownOpen(!isProfileDropdownOpen)}
              className="w-full flex items-center gap-3 p-2 rounded-xl hover:bg-[#292a27]/50 transition-colors text-left"
            >
              <div className="w-9 h-9 rounded-full bg-[#292a27] text-[#e3e3dd] flex items-center justify-center text-xs font-bold border border-[#43483f] shadow-inner">
                US
              </div>
              {!isSidebarCollapsed && (
                <div className="flex-1 min-w-0">
                  <p className="text-xs font-semibold text-[#e3e3dd] truncate">User Session</p>
                  <p className="text-[10px] text-[#c3c8bc] truncate">analyst@lumiq.ai</p>
                </div>
              )}
            </button>

            {/* Profile Dropdown */}
            {isProfileDropdownOpen && (
              <div className="absolute bottom-full left-0 mb-2 w-full min-w-[200px] bg-[#1e201d] border border-[#43483f] rounded-2xl shadow-xl p-2 z-50 animate-in fade-in slide-in-from-bottom-2">
                <div className="px-3 py-2 border-b border-[#43483f] text-[#c3c8bc]">
                  <p className="text-[9px] uppercase font-bold tracking-widest text-[#8d9287]">Active Workspace</p>
                  <p className="text-xs font-semibold text-[#e3e3dd] mt-0.5 truncate">
                    {uploadedFilename ? uploadedFilename : "Local Sandbox"}
                  </p>
                </div>
                <button 
                  onClick={() => {
                    setIsProfileDropdownOpen(false);
                    onNavItemClick("settings");
                  }}
                  className="w-full text-left px-3 py-2 text-xs text-[#e3e3dd] hover:bg-[#292a27] rounded-full flex items-center gap-2 mt-1 font-medium"
                >
                  <User size={13} className="text-[#8d9287]" />
                  View Account
                </button>
                {uploadedFilename && onCloseDataset && (
                  <button
                    onClick={() => {
                      setIsProfileDropdownOpen(false);
                      onCloseDataset();
                    }}
                    className="w-full text-left px-3 py-2 text-xs text-[#ffb4ab] hover:bg-[#93000a]/20 rounded-full flex items-center gap-2 font-medium"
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
        <header className="sticky top-0 z-30 flex items-center justify-between px-6 py-4 bg-[#141613]/90 border-b border-[#43483f] backdrop-blur-xl">
          {/* Left: Breadcrumbs & Mobile Menu trigger */}
          <div className="flex items-center gap-4">
            <button
              onClick={() => setIsMobileMenuOpen(true)}
              className="lg:hidden p-2 rounded-full bg-[#1e201d] text-[#e3e3dd] hover:bg-[#292a27]"
            >
              <Menu size={18} />
            </button>

            {/* Breadcrumb Navigation */}
            <nav className="hidden sm:flex items-center gap-2 text-xs font-medium text-[#c3c8bc]">
              <span className="hover:text-[#e3e3dd] transition-colors">Lumiq</span>
              <span>/</span>
              {uploadedFilename && (
                <>
                  <span className="hover:text-[#e3e3dd] max-w-[140px] truncate text-[#e3e3dd]">{uploadedFilename}</span>
                  <span>/</span>
                </>
              )}
              <span className="text-[#e3e3dd] font-semibold">
                {activeNavItem ? getBreadcrumbLabel(activeNavItem.id) : "Overview"}
              </span>
            </nav>
          </div>

          {/* Right: Search, Actions, Notifications, Theme toggle */}
          <div className="flex items-center gap-4">
            {/* Search Bar */}
            <div className="relative hidden md:block">
              <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none">
                <Search size={14} className="text-[#8d9287]" />
              </div>
              <input
                type="text"
                placeholder="Search csv tables, reports..."
                className="w-64 pl-10 pr-4 py-2 text-xs font-medium bg-[#1a1c19] text-[#e3e3dd] placeholder-[#8d9287] rounded-lg border border-[#43483f] focus:outline-none focus:border-[#9fbf8f] transition-all duration-200"
              />
            </div>

            {/* Notification alert Bell */}
            <div className="relative">
              <button
                onClick={() => setIsNotificationsOpen(!isNotificationsOpen)}
                className="p-2.5 rounded-full bg-[#1e201d] text-[#e3e3dd] hover:bg-[#292a27] transition-colors relative border border-[#43483f]"
              >
                <Bell size={15} />
                <span className="absolute top-1.5 right-1.5 w-2 h-2 rounded-full bg-[#9fbf8f] ring-2 ring-[#121411]" />
              </button>

              {/* Notification Popover Panel */}
              {isNotificationsOpen && (
                <div className="absolute right-0 mt-3 w-80 bg-[#1e201d] border border-[#43483f] rounded-2xl shadow-xl p-4 z-50 animate-in fade-in slide-in-from-top-2">
                  <div className="flex justify-between items-center pb-2 border-b border-[#43483f]">
                    <span className="text-xs font-semibold text-[#e3e3dd]">Recent Updates</span>
                    <button
                      onClick={() => setIsNotificationsOpen(false)}
                      className="text-[10px] font-bold text-[#9fbf8f] hover:underline"
                    >
                      Clear All
                    </button>
                  </div>
                  <div className="py-3 space-y-3">
                    <div className="flex gap-3">
                      <div className="w-7 h-7 rounded-xl bg-[#292a27] flex items-center justify-center shrink-0 border border-[#43483f]">
                        <ShieldCheck size={14} className="text-[#9fbf8f]" />
                      </div>
                      <div>
                        <p className="text-xs font-semibold text-[#e3e3dd]">Sandbox Ready</p>
                        <p className="text-[10px] text-[#c3c8bc] mt-0.5">Secure AI code sandbox is online.</p>
                      </div>
                    </div>
                  </div>
                </div>
              )}
            </div>

            {/* Theme Toggle */}
            <button
              onClick={toggleTheme}
              className="p-2.5 rounded-full bg-[#1e201d] text-[#e3e3dd] hover:bg-[#292a27] border border-[#43483f] transition-colors"
              title="Toggle Theme"
            >
              {isDarkMode ? <Sun size={15} /> : <Moon size={15} />}
            </button>

            {/* Status Indicator */}
            <div className="hidden lg:flex items-center gap-2.5 pl-4 border-l border-[#43483f]">
              <span className="relative flex h-2 w-2">
                <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-[#9fbf8f] opacity-75"></span>
                <span className="relative inline-flex rounded-full h-2 w-2 bg-[#9fbf8f]"></span>
              </span>
              <span className="text-[10px] font-bold tracking-widest text-[#9fbf8f] uppercase">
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

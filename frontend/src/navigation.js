// Single source of truth for the app's views. The sidebar and the router both
// read this list, so a view's allowed roles are declared in exactly one place.
// `roles: null` means every signed-in user (see the permission matrix in
// docs/SECURITY_AND_PERMISSIONS.md).

export const ROLES = { USER: "user", ADMIN: "admin" };

export const NAV_SECTIONS = [
  {
    title: "Workspace",
    items: [
      { path: "/", label: "Overview", icon: "home", roles: null },
      { path: "/analyze", label: "Analyze image", icon: "upload", roles: null },
      { path: "/batches", label: "Bulk analysis", icon: "stack", roles: null },
      { path: "/history", label: "History", icon: "clock", roles: null },
      { path: "/review", label: "Review queue", icon: "check", roles: null },
      { path: "/guidelines", label: "Brand guidelines", icon: "book", roles: null },
    ],
  },
  {
    title: "Account",
    items: [{ path: "/settings", label: "Settings", icon: "gear", roles: null }],
  },
  {
    title: "Administration",
        items: [
      { path: "/admin/users", label: "Users", icon: "users", roles: [ROLES.ADMIN] },
      { path: "/admin/access-requests", label: "Access requests", icon: "inbox", roles: [ROLES.ADMIN] },
    ],
  },
];

export const NAV_ITEMS = NAV_SECTIONS.flatMap((section) => section.items);

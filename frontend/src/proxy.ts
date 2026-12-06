import { NextResponse, type NextRequest } from "next/server";

/** Session cookie names set by the API (`__Host-` prefix in production). */
const SESSION_COOKIES = ["cw_session", "__Host-cw_session"] as const;

/**
 * Optimistic route protection: visitors without a session cookie are sent to
 * /login before any app code loads. The cookie is only *present* here, not
 * verified; the API validates it on every request and <AuthGuard> handles
 * expired or revoked sessions.
 */
export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  const hasSession = SESSION_COOKIES.some((name) => request.cookies.has(name));

  if (pathname === "/") {
    return NextResponse.redirect(new URL(hasSession ? "/dashboard" : "/login", request.url));
  }
  if (!hasSession) {
    const login = new URL("/login", request.url);
    login.searchParams.set("next", `${pathname}${search}`);
    return NextResponse.redirect(login);
  }
  return NextResponse.next();
}

export const config = {
  // Everything is protected except the public auth pages, the API proxy,
  // Next.js internals and public files. New app routes are protected by default.
  matcher: [
    "/((?!(?:login|register|forgot-password|reset-password)(?:/|$)|api/|_next/static|_next/image|icon.svg|manifest.webmanifest|favicon.ico).*)",
  ],
};

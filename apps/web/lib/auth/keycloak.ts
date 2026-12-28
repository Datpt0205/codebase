"use client";

import Keycloak, { type KeycloakInitOptions } from "keycloak-js";
import { KEYCLOAK_CLIENT_ID, KEYCLOAK_REALM, KEYCLOAK_URL } from "./config";

/**
 * Single keycloak-js instance for the whole app. keycloak-js may only be
 * `init()`-ed once, so the instance is created lazily and shared. Access/refresh
 * tokens live only in this in-memory object — never in localStorage.
 */

let instance: Keycloak | null = null;

export function getKeycloak(): Keycloak {
  if (instance === null) {
    instance = new Keycloak({
      url: KEYCLOAK_URL,
      realm: KEYCLOAK_REALM,
      clientId: KEYCLOAK_CLIENT_ID,
    });
  }
  return instance;
}

let initialised: Promise<boolean> | null = null;

/**
 * `init()` once per page load, whoever asks. keycloak-js refuses a second
 * `init()` on its instance ("can only be initialized once"), and the provider
 * that asks can be mounted twice in one load: antd wraps the whole tree in a
 * motion provider the first time the theme turns motion off, which it does
 * when the browser asks for reduced motion (Windows Server's default), and
 * everything under it mounts again (found at the site). The
 * first call's promise answers every later one; a failed init stays failed
 * until the page is reloaded, which is what "Thử lại" does.
 */
export function initKeycloak(options: KeycloakInitOptions): Promise<boolean> {
  initialised ??= getKeycloak().init(options);
  return initialised;
}

import i18n from "i18next";
import { initReactI18next } from "react-i18next";

void i18n.use(initReactI18next).init({
  resources: {
    en: {
      translation: {
        navigation: {
          workspace: "Workspace",
          main: "Main navigation",
          skipToContent: "Skip to main content",
          workspaces: "Workspaces",
          localMode: "Local mode",
        },
        settings: {
          language: "Language",
          french: "French",
          english: "English",
          darkMode: "Dark mode",
          lightMode: "Light mode",
        },
        workspace: {
          eyebrow: "SENSORIQ / DATA",
          title: "Workspaces",
          description: "Organize your scientific data and analysis projects.",
          listTitle: "Your workspaces",
          listDescription: "Workspaces available to your local profile.",
          count_one: "{{count}} workspace",
          count_other: "{{count}} workspaces",
        },
        workspaces: {
          loading: "Loading workspaces…",
          errorTitle: "Unable to load workspaces",
          loadFailed: "Check that SensorIQ is running, then try again.",
          retry: "Retry",
          emptyTitle: "No workspaces yet",
          emptyDescription: "Your workspaces will appear here when they are available.",
          noDescription: "No description",
          state: {
            active: "Active",
            archived: "Archived",
            deleting: "Deleting",
          },
        },
        session: {
          bootstrapErrorTitle: "Unable to open session",
          bootstrapFailed: "The local session could not be opened. Restart SensorIQ.",
          required: "The local session is missing. Restart SensorIQ to reconnect.",
          logout: "Sign out",
          logoutErrorTitle: "Unable to sign out",
          closed: "You have signed out. Restart SensorIQ to open a new session.",
          logoutFailed: "The session could not be closed. Please try again.",
        },
        footer: {
          local: "Data stays on this device",
        },
      },
    },
    fr: {
      translation: {
        navigation: {
          workspace: "Espace de travail",
          main: "Navigation principale",
          skipToContent: "Aller au contenu principal",
          workspaces: "Espaces",
          localMode: "Mode local",
        },
        settings: {
          language: "Langue",
          french: "Français",
          english: "Anglais",
          darkMode: "Mode sombre",
          lightMode: "Mode clair",
        },
        workspace: {
          eyebrow: "SENSORIQ / DONNÉES",
          title: "Espaces de travail",
          description: "Organisez vos données scientifiques et vos projets d’analyse.",
          listTitle: "Vos espaces",
          listDescription: "Espaces disponibles pour votre profil local.",
          count_one: "{{count}} espace",
          count_other: "{{count}} espaces",
        },
        workspaces: {
          loading: "Chargement des espaces…",
          errorTitle: "Impossible de charger les espaces",
          loadFailed: "Vérifiez que SensorIQ fonctionne, puis réessayez.",
          retry: "Réessayer",
          emptyTitle: "Aucun espace pour le moment",
          emptyDescription: "Vos espaces apparaîtront ici lorsqu’ils seront disponibles.",
          noDescription: "Aucune description",
          state: {
            active: "Actif",
            archived: "Archivé",
            deleting: "Suppression",
          },
        },
        session: {
          bootstrapErrorTitle: "Ouverture de session impossible",
          bootstrapFailed: "La session locale n’a pas pu être ouverte. Redémarrez SensorIQ.",
          required: "La session locale est absente. Redémarrez SensorIQ pour vous reconnecter.",
          logout: "Déconnexion",
          logoutErrorTitle: "Déconnexion impossible",
          closed: "Vous êtes déconnecté. Redémarrez SensorIQ pour ouvrir une nouvelle session.",
          logoutFailed: "La session n’a pas pu être fermée. Réessayez.",
        },
        footer: {
          local: "Les données restent sur cet appareil",
        },
      },
    },
  },
  lng: navigator.language.toLowerCase().startsWith("en") ? "en" : "fr",
  fallbackLng: "fr",
  interpolation: { escapeValue: false },
});

export default i18n;

from __future__ import annotations

from string import ascii_lowercase, ascii_letters, digits
from enum import StrEnum

class Dependency:
    class Ver(StrEnum): #helper class
        BELOW = "<"
        AT_MOST = "<="
        EQUALS = "=="
        AT_LEAST = ">="
        ABOVE = ">"

    def __init__(self, pluginId: str):
        self.pluginId: str = pluginId
        self.pluginVersion: tuple[int, int, int] = (0, 0, 0)
        self.comparison: str = Dependency.Ver.ABOVE
        self.startAfter: bool = False #whether the plugin has to start AFTER or BEFORE the origin plugin

    def __call__(self, comparison: str, major: int, minor: int, patch: int) -> Dependency:
        """
        Set dependant's version requirements
        
        :param comparison (str): Expression to match version with (>, >=, ==, <=, <). Helpers available at Dependency.Ver.*;
        :param major (int): MAJOR part of  semver
        :param minor (int): MINOR part of  semver
        :param patch (int): PATCH part of  semver 
        """
        if comparison not in [
            Dependency.Ver.BELOW, Dependency.Ver.AT_MOST, Dependency.Ver.EQUALS, Dependency.Ver.AT_LEAST, Dependency.Ver.ABOVE ]:
            raise ValueError("Unsupported comparison")
        
        if any(isinstance(x, bool) or not isinstance(x, int) for x in (major, minor, patch)):
            raise TypeError("Version parts are not integers")
        if major < 0 or minor < 0 or patch < 0:
            raise ValueError("Version parts can't be sub-zero integers")
        
        self.comparison = comparison
        self.pluginVersion = (major, minor, patch)
        return self

    def after(self, value: bool = True) -> Dependency:
        """
        Reverses the boot order for this dependency. Use when hooking into internals of other plugins.

        When set to false:
        > Dependency -> Your Plugin

        When set to true:
        > Your Plugin -> Dependency
        """
        if not isinstance(value, bool): raise TypeError
        self.startAfter = value
        return self



class Manifest:
    def __init__(self, ID: str) -> None:
        """
        Return in myManifest. ID and version are mandatory.

        ## Usage:
        ```
            ...
            def myManifest(self) -> Manifest:
                return Manifest("myplugin") \\
                    .version(0, 0, 1)
        ```
    
        :param ID (str): Lowercase string (a-z0-9.); Used for querying/lookup of your plugin, make sure the ID doesn't conflict with any other plugins. (3-48 characters)
        """
        if not isinstance(ID, str): raise TypeError("ID is not a string")
        if len(ID) < 3 or len(ID) > 48: raise ValueError("Unsupported ID length")
        for char in ID:
            if char not in ascii_lowercase+digits+".": raise ValueError("ID contains unsupported characters (a-z, 0-9 and dots allowed)")
        if ID.startswith(".") or ID.endswith(".") or ".." in ID:
            raise ValueError("ID cannot start/end with '.' or contain '..'")


        #identification
        self.__id: str = ID #unique, user-defined, for looking up/querying plugins (e.g. "http", "auth")
        self.__version: tuple[int, int, int] | None = None #semver (major.minor.patch)
        self.__displayName: str | None = None 

        #credits
        self.__authors: list[str] = []
        self.__website: str | None = None

        #framework
        self.__dependsOn: list[Dependency] = [] #list of plugin IDs
        self.__sourceDir: str | None = None #dont create src dir if set to none

    def isValid(self) -> bool:
        """Whether the manifest is valid"""
        return isinstance(self.__version, tuple)

    def getId(self) -> str: return self.__id


    def version(self, major: int, minor: int, patch: int) -> Manifest:
        """
        Sets plugin version in the manifest. Use semantic versioning

        :param major (int): MAJOR version when you make incompatible API changes
        :param minor (int): MINOR version when you add functionality in a backward compatible manner
        :param patch (int): PATCH version when you make backward compatible bug fixes
        """
        if any(isinstance(x, bool) or not isinstance(x, int) for x in (major, minor, patch)):
            raise TypeError("Version parts are not integers")
        if major < 0 or minor < 0 or patch < 0: raise ValueError("Version parts can't be sub-zero integers")

        self.__version = (major, minor, patch)
        return self
    
    def getVersion(self) -> tuple[int, int, int] | None: return self.__version
    def getVersionString(self) -> str:
        if self.__version is None: raise ValueError("Version is not defined")
        major, minor, patch = self.__version
        return f"{major}.{minor}.{patch}"


    def displayName(self, name: str) -> Manifest:
        """
        Sets plugin's display name. Any non-empty string allowed (max length - 48)

        :param name (str): New display name
        """
        if not isinstance(name, str): raise TypeError("Display name is not a string")
        if len(name) == 0: raise ValueError("Display name is empty")
        if len(name) > 48: raise ValueError("Unsupported display name length")

        self.__displayName = name
        return self
    
    def getDisplayName(self) -> str:
        return self.__displayName or self.__id


    def authors(self, *authors: str) -> Manifest:
        """
        Adds people to plugin's author list

        :param authors (str): Any non-empty string allowed (max length - 96)
        """
        for author in authors:
            if not isinstance(author, str): raise TypeError("Author name is not a string")
            if len(author) == 0: raise ValueError("Author name is empty")
            if len(author) > 96: raise ValueError("Unsupported author name length")

            self.__authors.append(author)
        return self
    
    def getAuthors(self) -> list[str]: return self.__authors


    def website(self, url: str) -> Manifest:
        """
        Sets plugin's website URL.

        :param url (str): Any string up to 256-char, starting with `https://`
        """
        if not isinstance(url, str): raise TypeError("Website URL is not a string")
        if len(url) > 256: raise ValueError("Unsupported website URL length")
        if not url.startswith("https://"): raise ValueError(f"Invalid website URL provided (only https accepted)")

        self.__website = url
        return self
    def getWebsite(self) -> str | None:
        return self.__website

    def dependencies(self, *deps: Dependency) -> Manifest:
        """
        Add dependencies your plugin needs

        :param deps (Dependency): dependencies
        """
        for dep in deps:
            if not isinstance(dep, Dependency): raise TypeError("Dependency is not of type 'Dependency'")
            self.__dependsOn.append(dep)
        return self
    
    def getDependencies(self) -> list[Dependency]:
        return self.__dependsOn


    def sourceDir(self, directoryName: str | None) -> Manifest:
        """
        Set your plugin's source directory, if your plugin runs any user-generated code. Set to None to disable

        :param directoryName (str|None): Directory name (3-48 characters, a-zA-Z0-9 and _. allowed); Set to None to disable automatic creation
        """
        if not isinstance(directoryName, str) and directoryName != None: raise TypeError("Source directory name is not string or None")
        if isinstance(directoryName, str):
            if len(directoryName) < 3 or len(directoryName) > 48: raise ValueError("Unsupported source directory name length")
            for char in directoryName:
                if char not in ascii_letters+digits+"_.": raise ValueError("Source directory name contains unsupported characters")
         
        self.__sourceDir = directoryName
        return self
    
    def getSourceDir(self) -> str | None:
        return self.__sourceDir
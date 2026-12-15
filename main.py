from airflake.plugins import Plugin, Manifest, Dependency

print(
    Manifest("xyz.xellu.myplugin").version(1, 1, 0) \
            .displayName("My Plugin") \
            .dependencies(
                Dependency("af.http!").after(),
                Dependency("af.http.ws")(">=", 1, 1, 0),
            ) \
            .sourceDir("hEllo") \
            .isValid()
)
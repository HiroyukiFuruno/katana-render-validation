pub const CASES: &[(&str, &str, &str)] = &[
    (
        "let weight = snapshot\n            .bytes()\n            .len()\n            .saturating_add(path.as_os_str().len())\n            .saturating_add(ENTRY_OVERHEAD);",
        "let weight = 0;",
        "resource-loader:cache",
    ),
    (
        "let weight = snapshot\n            .bytes()\n            .len()\n            .saturating_add(path.as_os_str().len())\n            .saturating_add(ENTRY_OVERHEAD);",
        "let weight = snapshot.bytes().len();",
        "resource-loader:cache",
    ),
    (
        "let weight = snapshot\n            .bytes()\n            .len()\n            .saturating_add(path.as_os_str().len())\n            .saturating_add(ENTRY_OVERHEAD);",
        "let weight = other\n            .bytes()\n            .len()\n            .saturating_add(path.as_os_str().len())\n            .saturating_add(ENTRY_OVERHEAD);",
        "resource-loader:cache",
    ),
    (
        "let weight = snapshot\n            .bytes()\n            .len()\n            .saturating_add(path.as_os_str().len())\n            .saturating_add(ENTRY_OVERHEAD);",
        "let weight = snapshot\n            .bytes()\n            .len()\n            .saturating_add(other.as_os_str().len())\n            .saturating_add(ENTRY_OVERHEAD);",
        "resource-loader:cache",
    ),
    (
        "let weight = snapshot\n            .bytes()\n            .len()\n            .saturating_add(path.as_os_str().len())\n            .saturating_add(ENTRY_OVERHEAD);",
        "let weight = snapshot\n            .bytes()\n            .len()\n            .saturating_add(path.as_os_str().len())\n            .saturating_add(0);",
        "resource-loader:cache",
    ),
    (
        "cache.run_pending_tasks();",
        "other.run_pending_tasks();",
        "resource-loader:cache",
    ),
    (
        "cache.run_pending_tasks();",
        "run_pending_tasks!(cache);",
        "resource-loader:cache",
    ),
    (
        "cache.run_pending_tasks();",
        "cache.invalidate_all();",
        "resource-loader:cache",
    ),
    (
        "cache.run_pending_tasks();",
        "cache.run_pending_tasks(extra);",
        "resource-loader:cache",
    ),
    (
        "cache.run_pending_tasks();",
        "noop();",
        "resource-loader:cache",
    ),
    (
        "cache.insert(path.to_path_buf(), snapshot.clone());",
        "#[cfg(any())]\ncache.insert(path.to_path_buf(), snapshot.clone());",
        "resource-loader:cache",
    ),
    (
        "cache.run_pending_tasks();",
        "#[cfg(any())]\ncache.run_pending_tasks();",
        "resource-loader:cache",
    ),
    (
        "cache.run_pending_tasks();",
        "#[cfg(any())] (cache.run_pending_tasks());",
        "resource-loader:cache",
    ),
    (
        "cache.run_pending_tasks();",
        "#[cfg_attr(all(), cfg(any()))]\ncache.run_pending_tasks();",
        "resource-loader:cache",
    ),
    (
        "Self::read_snapshot(file, before)",
        "Self::read_snapshot(file, after)",
        "resource-loader:snapshot",
    ),
    (
        "Self::cached(cache, path, &before)",
        "Self::cached(cache, path, &after)",
        "resource-loader:cache",
    ),
    (
        "return Ok(snapshot);",
        "return Ok(other);",
        "resource-loader:cache",
    ),
    (
        "before != after || before.len != bytes.len() as u64",
        "before != after && before.len != bytes.len() as u64",
        "resource-loader:changed",
    ),
    (
        "std::io::Error::other(\"resource changed while reading\")",
        "std::io::Error::other(\"unrelated failure\")",
        "resource-loader:changed",
    ),
    (
        "CACHE.get_or_init(Self::cache)",
        "CACHE.get_or_init(other)",
        "resource-loader:cache",
    ),
    (
        "identity: after,",
        "identity: before,",
        "resource-loader:result",
    ),
    (
        "ResourceContent::Text(text) => text.as_bytes(),",
        "ResourceContent::Text(text) => text.as_str(),",
        "resource-loader:accessors",
    ),
    (
        "Ok(text) => ResourceContent::Text(Arc::new(text)),",
        "Ok(other) => ResourceContent::Text(Arc::new(text)),",
        "resource-loader:content",
    ),
    (
        "file.read_to_end(&mut bytes)?;",
        "file.read_to_string(&mut bytes)?;",
        "resource-loader:bytes-read",
    ),
    (
        "self.digest.get_or_init(|| {",
        "self.other.get_or_init(|| {",
        "resource-loader:accessors",
    ),
    (
        "ResourceContent::Binary(bytes) => bytes,",
        "ResourceContent::Binary(bytes) => &[],",
        "resource-loader:accessors",
    ),
];

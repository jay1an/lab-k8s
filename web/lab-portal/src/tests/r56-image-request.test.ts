import { describe, expect, it } from "vitest";
import { parseImagePackages } from "../lib/image_request_packages";

describe("R56 image package parsing", () => {
  it("支持 ==、空格、无版本和逗号/换行分隔", () => {
    expect(parseImagePackages("numpy==1.26.4, pandas 2.0.0\nscipy\nnumpy 1.26.4")).toEqual({
      packages: [
        { name: "numpy", version: "1.26.4" },
        { name: "pandas", version: "2.0.0" },
        { name: "scipy" },
        { name: "numpy", version: "1.26.4" },
      ],
      error: null,
    });
  });

  it("不把不支持的约束错拆、丢弃或改写", () => {
    for (const input of ["numpy>=1.26.4", "numpy~=1.26", "numpy[extra]", "numpy==1.26.*", "numpy==1.26.4; python_version<'3.12'"]) {
      const parsed = parseImagePackages(input);
      expect(parsed.packages).toEqual([]);
      expect(parsed.error).toMatch(/不支持的版本约束|包名或版本不合法/);
    }
  });

  it("逗号和换行可以混合，空项忽略", () => {
    expect(parseImagePackages("\n numpy==1.26.4,,\n pandas ,\n").packages).toEqual([
      { name: "numpy", version: "1.26.4" },
      { name: "pandas" },
    ]);
  });
});

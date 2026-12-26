Memelang v0.6.0-beta — download and go.

  tar xzf memelang-v0.6.0-beta-linux-x86_64.tar.gz
  ./memelang run hello.meme

That's it. Write programs as plain English in .meme files.

  print "hello, world"

  for i from 1 to 10:
      if i % 15 == 0:
          print "FizzBuzz"
      ...

  ./memelang run fizzbuzz.meme
  ./memelang build fizzbuzz.meme -o fizzbuzz   # native executable

Requirements:
- any C compiler as `cc` on PATH (gcc or clang; the compiler emits C11)
- Linux x86_64 (the compiler binary is static — no glibc version concerns)

What you get:
- memelang           the driver (run / build / transpile / check)
- memelang-compiler  the compiler itself — 100% compiled Memelang: a
                     Memelang-authored lexer, parser, type-checker and
                     C code generator, transpiled to C by its own
                     transpiler, then compiled with cc. No interpreter,
                     no VM, no Python, no dependencies.

Learn the language: https://github.com/ahardy11397/memelang
Report issues:      https://github.com/ahardy11397/meme-transpiler-c/issues

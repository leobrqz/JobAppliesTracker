// Compatibility marker compiled as app/frontend/node.exe in the portable ZIP.
// The immutable v0.3.0 launcher/updater validates that path as a Windows
// executable before applying an update. Newer versions serve the static web
// interface from the FastAPI process and never execute this file; it is not
// Node.js and contains no runtime.
using System;
using System.Reflection;

[assembly: AssemblyTitle("JobTracker frontend compatibility marker")]
[assembly: AssemblyDescription("Not Node.js. The portable JobTracker serves its static interface from the local backend.")]
[assembly: AssemblyProduct("JobTracker")]
[assembly: AssemblyCompany("JobAppliesTracker")]

class Program
{
    static int Main()
    {
        Console.Error.WriteLine("JobTracker serves its interface from the local backend. This file is only a compatibility marker for older updaters.");
        return 1;
    }
}
